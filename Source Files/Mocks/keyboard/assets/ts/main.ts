import { IOSKeyboard } from "./keyboard.js";
import type { Language } from "./spellcheck.js";
import { getStrategy, listStrategies, registerStrategy, setActiveStrategy, setLogger } from "./strategies.js";

const input = document.getElementById("text-input") as HTMLTextAreaElement | null;
const rows = document.getElementById("keyboard-rows");
const quickType = document.getElementById("quick-type");
const popup = document.getElementById("key-popup");

if (!input || !rows || !quickType || !popup) {
  throw new Error("Keyboard mock: missing DOM elements");
}

function logDecision(message: string): void {
  console.info(message);
}

setLogger((decision) => {
  const candidates = decision.candidates
    .slice(0, 5)
    .map((candidate) => `${candidate.word}(${candidate.count})`)
    .join(" ");
  const suffix = candidates.length > 0 ? ` [${candidates}]` : "";
  logDecision(
    `autocorrect [${decision.strategy}] "${decision.typedWord}" → ${decision.replacement ? `"${decision.replacement}"` : "kept"}${suffix}`
  );
});

const keyboard = new IOSKeyboard({
  input,
  rows,
  quickType,
  popup,
  initialLanguage: "en",
  onChangeLanguage: (language: Language) => {
    input.lang = language === "de" ? "de" : "en";
  }
});

setActiveStrategy("hunspell-freq");

// Console API for testing autocorrect improvements without a rebuild:
// keyboardMock.setActiveStrategy("off") | registerStrategy({...}) | keyboard.getLanguage()
const keyboardMock = {
  keyboard,
  registerStrategy,
  setActiveStrategy,
  getStrategy,
  listStrategies
};

declare global {
  interface Window {
    keyboardMock: typeof keyboardMock;
  }
}
window.keyboardMock = keyboardMock;
