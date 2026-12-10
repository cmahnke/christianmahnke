export type Language = "en" | "de";

import NSpell from "nspell";
import enDic from "../dictionaries/en.dic?url";
import enAff from "../dictionaries/en.aff?url";
import deDic from "../dictionaries/de.dic?url";
import deAff from "../dictionaries/de.aff?url";

const sources: Record<Language, { dic: string; aff: string }> = {
  en: { dic: enDic, aff: enAff },
  de: { dic: deDic, aff: deAff }
};

const spellers = new Map<Language, Promise<NSpell>>();
const dictionaryIndexes = new Map<Language, Promise<Map<string, string>>>();

export interface SpellCandidate {
  word: string;
  distance: number;
}

export async function loadSpellchecker(language: Language): Promise<NSpell> {
  let spell = spellers.get(language);
  if (!spell) {
    spell = (async () => {
      const { dic, aff } = sources[language];
      const [dicText, affText] = await Promise.all([fetch(dic).then((r) => r.text()), fetch(aff).then((r) => r.text())]);
      return new NSpell({ aff: affText, dic: dicText });
    })();
    spellers.set(language, spell);
  }
  return spell;
}

// Lowercased word → canonical dictionary form, parsed from the Hunspell .dic (word/flags lines).
async function loadDictionaryIndex(language: Language): Promise<Map<string, string>> {
  let index = dictionaryIndexes.get(language);
  if (!index) {
    index = (async () => {
      const { dic } = sources[language];
      const text = await fetch(dic).then((r) => r.text());
      const map = new Map<string, string>();
      for (const line of text.split("\n").slice(1)) {
        const entry = line.trim();
        if (!entry) {
          continue;
        }
        const slash = entry.indexOf("/");
        const space = entry.search(/\s/);
        const end = slash === -1 ? space : space === -1 ? slash : Math.min(slash, space);
        const word = end === -1 ? entry : entry.slice(0, end);
        if (word.length > 0 && !map.has(word.toLowerCase())) {
          map.set(word.toLowerCase(), word);
        }
      }
      return map;
    })();
    dictionaryIndexes.set(language, index);
  }
  return index;
}

export async function isCorrect(word: string, language: Language): Promise<boolean> {
  const spell = await loadSpellchecker(language);
  return spell.correct(word);
}

export async function suggestCorrections(word: string, language: Language): Promise<string[]> {
  const spell = await loadSpellchecker(language);
  return spell.suggest(word);
}

const LETTERS = "abcdefghijklmnopqrstuvwxyzäöüß'";

function edits1(word: string): Set<string> {
  const result = new Set<string>();
  for (let i = 0; i < word.length; i++) {
    const a = word.slice(0, i);
    const b = word.slice(i);
    result.add(a + b.slice(1));
    if (b.length > 1) {
      result.add(a + b[1] + b[0] + b.slice(2));
    }
    for (const letter of LETTERS) {
      result.add(a + letter + b.slice(1));
    }
  }
  for (let i = 0; i <= word.length; i++) {
    const a = word.slice(0, i);
    for (const letter of LETTERS) {
      result.add(a + letter + word.slice(i));
    }
  }
  return result;
}

// Bounded Damerau-Levenshtein distance with early exit.
export function editDistance(a: string, b: string, max: number = 3): number {
  if (Math.abs(a.length - b.length) > max) {
    return max + 1;
  }
  const previousPrevious = new Array<number>(b.length + 1).fill(0);
  const previous = new Array<number>(b.length + 1);
  const current = new Array<number>(b.length + 1);
  for (let j = 0; j <= b.length; j++) {
    previous[j] = j;
  }
  for (let i = 1; i <= a.length; i++) {
    current[0] = i;
    let rowMin = i;
    for (let j = 1; j <= b.length; j++) {
      const cost = a[i - 1] === b[j - 1] ? 0 : 1;
      let value = Math.min(current[j - 1] + 1, previous[j] + 1, previous[j - 1] + cost);
      if (i > 1 && j > 1 && a[i - 1] === b[j - 2] && a[i - 2] === b[j - 1]) {
        value = Math.min(value, previousPrevious[j - 2] + 1);
      }
      current[j] = value;
      if (value < rowMin) {
        rowMin = value;
      }
    }
    if (rowMin > max) {
      return max + 1;
    }
    for (let j = 0; j <= b.length; j++) {
      previousPrevious[j] = previous[j];
      previous[j] = current[j];
    }
  }
  return previous[b.length];
}

// Dictionary-backed edit-distance search: distance 1 first, escalating to distance 2 only when needed.
async function dictionaryEdits(lower: string, dictionary: Map<string, string>): Promise<string[]> {
  const level1: string[] = [];
  for (const edit of edits1(lower)) {
    if (edit !== lower && dictionary.has(edit)) {
      level1.push(edit);
    }
  }
  if (level1.length > 0 || lower.length < 5) {
    return level1;
  }
  const level2 = new Set<string>();
  for (const edit of edits1(lower)) {
    for (const edit2 of edits1(edit)) {
      if (edit2 !== lower) {
        const canonical = dictionary.get(edit2);
        if (canonical) {
          level2.add(edit2);
          if (level2.size >= 50) {
            return [...level2];
          }
        }
      }
    }
  }
  return [...level2];
}

// Candidate generation independent of the frequency lists: Hunspell suggestions plus
// dictionary-backed edit-distance search, deduplicated (canonical dictionary form wins).
export async function getCandidates(word: string, language: Language): Promise<SpellCandidate[]> {
  const lower = word.toLowerCase();
  const [spell, dictionary] = await Promise.all([loadSpellchecker(language), loadDictionaryIndex(language)]);
  const combined = new Map<string, string>();
  for (const suggestion of spell.suggest(word)) {
    if (!combined.has(suggestion.toLowerCase())) {
      combined.set(suggestion.toLowerCase(), suggestion);
    }
  }
  for (const edit of await dictionaryEdits(lower, dictionary)) {
    const canonical = dictionary.get(edit);
    if (canonical) {
      combined.set(edit, canonical);
    }
  }
  const candidates: SpellCandidate[] = [];
  // Case-only fix: the lowercase form exists in the dictionary with different casing
  // (German noun capitalization, English "i" → "I").
  const canonicalForm = dictionary.get(lower);
  if (canonicalForm && canonicalForm !== word) {
    candidates.push({ word: canonicalForm, distance: 0 });
  }
  for (const [key, candidate] of combined) {
    if (key !== lower && candidate.toLowerCase() !== lower) {
      candidates.push({ word: candidate, distance: editDistance(lower, key, 3) });
    }
  }
  return candidates;
}
