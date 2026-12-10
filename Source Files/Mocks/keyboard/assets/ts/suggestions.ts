import type { Language } from "./spellcheck.js";
import { isCorrect, getCandidates } from "./spellcheck.js";
import { completePrefix, rankByFrequency } from "./frequencies.js";

export interface Suggestion {
  text: string;
  label: string;
  kind: "typed" | "completion" | "correction";
}

export async function getSuggestions(currentWord: string, language: Language): Promise<Suggestion[]> {
  const word = currentWord.trim();
  if (word.length === 0) {
    return [];
  }
  const completions = completePrefix(word, language, 3);
  const correct = await isCorrect(word, language);

  if (correct) {
    const [first, second] = completions.filter((entry) => entry.toLowerCase() !== word.toLowerCase());
    return compact([suggestion(first ?? "", "completion"), suggestion(word, "typed"), suggestion(second ?? "", "completion")]);
  }

  const candidates = (await getCandidates(word, language)).filter((candidate) => candidate.word.toLowerCase() !== word.toLowerCase());
  // Corrections and prefix completions compete by frequency, like the iOS quick-type bar.
  const [best, runnerUp] = rankByFrequency([...candidates, ...completions.map((completion) => ({ word: completion }))], language).map(
    (entry) => entry.word
  );
  return compact([
    { ...suggestion(word, "typed"), label: `“${word}”` },
    suggestion(best ?? "", "correction"),
    suggestion(runnerUp ?? "", "correction")
  ]);
}

function suggestion(text: string, kind: Suggestion["kind"]): Suggestion {
  return { text, label: text, kind };
}

function compact(suggestions: Suggestion[]): Suggestion[] {
  return suggestions.filter((suggestion) => suggestion.text.length > 0);
}

// Builds the word directly before the caret, or "" if none.
export function currentWordBeforeCaret(text: string, caret: number): string {
  const before = text.slice(0, caret);
  const match = before.match(/[^\s!?.¡¿,:;()[\]{}"'«»„“”]+$/u);
  return match ? match[0] : "";
}
