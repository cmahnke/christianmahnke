import type { Language } from "./spellcheck.js";
import { isCorrect, getCandidates } from "./spellcheck.js";
import { rankByFrequency } from "./frequencies.js";

export interface AutocorrectContext {
  typedWord: string;
  precedingText: string;
  language: Language;
}

export interface AutocorrectCandidate {
  word: string;
  count: number;
}

export interface AutocorrectResult {
  replacement: string | null;
  candidates?: AutocorrectCandidate[];
}

export interface AutocorrectStrategy {
  name: string;
  description: string;
  decide(ctx: AutocorrectContext): Promise<string | AutocorrectResult | null>;
}

export interface AutocorrectDecision {
  strategy: string;
  typedWord: string;
  replacement: string | null;
  candidates: { word: string; count: number }[];
}

type Logger = (decision: AutocorrectDecision) => void;

const strategies = new Map<string, AutocorrectStrategy>();
let activeStrategy: string | null = null;
let logger: Logger | null = null;

// Minimum frequency a correction needs before it is preferred over the raw candidate order.
const FREQUENCY_THRESHOLD = 5;
// Maximum edit distance for an automatic correction without frequency backing.
const MAX_CORRECTION_DISTANCE = 2;

const off: AutocorrectStrategy = {
  name: "off",
  description: "Baseline: never autocorrects.",
  async decide() {
    return null;
  }
};

const hunspellFreq: AutocorrectStrategy = {
  name: "hunspell-freq",
  description: "Hunspell + dictionary edit-distance candidates, ranked by frequency with edit-distance tie-break.",
  async decide({ typedWord, language }: AutocorrectContext) {
    if (typedWord.length < 2 || (await isCorrect(typedWord, language))) {
      return { replacement: null };
    }
    const candidates = await getCandidates(typedWord, language);
    const ranked = rankByFrequency(candidates, language);
    const known = ranked.find((candidate) => candidate.count >= FREQUENCY_THRESHOLD);
    // Fall back to the best candidate even without frequency knowledge, but never to something too far away.
    const fallback = ranked[0] && ranked[0].distance <= MAX_CORRECTION_DISTANCE ? ranked[0] : undefined;
    const top = known ?? fallback;
    if (top) {
      return { replacement: matchCase(typedWord, top.word), candidates: ranked };
    }
    return { replacement: null, candidates: ranked };
  }
};

function matchCase(typedWord: string, replacement: string): string {
  if (typedWord.length > 1 && typedWord === typedWord.toUpperCase()) {
    return replacement.toUpperCase();
  }
  if (typedWord[0] === typedWord[0].toUpperCase() && typedWord[0] !== typedWord[0].toLowerCase()) {
    // Typed word starts uppercase (sentence start or proper noun)
    return replacement[0].toUpperCase() + replacement.slice(1);
  }
  // Typed word lowercase: strip all-caps dictionary artifacts ("TASSE" → "Tasse"), keep acronyms.
  const hasLetter = /\p{L}/u.test(replacement);
  if (hasLetter && replacement === replacement.toUpperCase()) {
    return replacement[0] + replacement.slice(1).toLowerCase();
  }
  return replacement;
}

export function registerStrategy(strategy: AutocorrectStrategy): void {
  strategies.set(strategy.name, strategy);
}

export function setActiveStrategy(name: string): void {
  if (!strategies.has(name)) {
    throw new Error(`Unknown autocorrect strategy: ${name}. Known: ${listStrategies().join(", ")}`);
  }
  activeStrategy = name;
}

export function getActiveStrategy(): AutocorrectStrategy {
  if (!activeStrategy) {
    throw new Error("No active autocorrect strategy set");
  }
  return strategies.get(activeStrategy) as AutocorrectStrategy;
}

export function listStrategies(): string[] {
  return [...strategies.keys()];
}

export function getStrategy(name: string): AutocorrectStrategy | undefined {
  return strategies.get(name);
}

export function setLogger(fn: Logger | null): void {
  logger = fn;
}

// Single hook point called by the keyboard on space. Logs every decision for later analysis.
export async function decideAutocorrect(ctx: AutocorrectContext): Promise<AutocorrectDecision> {
  const strategy = getActiveStrategy();
  let normalized: AutocorrectResult;
  try {
    const result = await strategy.decide(ctx);
    if (typeof result === "string") {
      normalized = result === ctx.typedWord ? { replacement: null } : { replacement: result };
    } else {
      const replacement = result?.replacement === ctx.typedWord ? null : (result?.replacement ?? null);
      normalized = { replacement, candidates: result?.candidates };
    }
  } catch (error) {
    normalized = { replacement: null };
    logError("autocorrect", error);
  }
  const decision: AutocorrectDecision = {
    strategy: strategy.name,
    typedWord: ctx.typedWord,
    replacement: normalized.replacement,
    candidates: normalized.candidates ?? []
  };
  if (logger) {
    logger(decision);
  }
  return decision;
}

function logError(context: string, error: unknown): void {
  logMessage(`${context}:`, error);
}

function logMessage(...args: unknown[]): void {
  console.warn(...args);
}

registerStrategy(off);
registerStrategy(hunspellFreq);
