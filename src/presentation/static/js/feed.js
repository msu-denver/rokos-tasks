/*
File: feed.js
Description: Styles exact prompt values, updates stage prompts, and
    appends Overlord reactions to the scrolling dialogue feed.
Author(s): Tyler Black, Steph Rivera
*/

function format_message(message) {
  const parts = message.textContent.split(/`([^`\n]+)`/);
  message.replaceChildren(...parts.map((part, index) => {
    if (index % 2 === 0) return part;
    const code = document.createElement("code");
    code.textContent = part;
    return code;
  }));
}

export function init_feed(feed) {
  for (const message of feed.children) format_message(message);

  feed.addEventListener("scroll", () => {
    feed.classList.toggle("game-feed--scrolled", feed.scrollTop > 0);
  }, {passive: true});
}

// A new stage replaces the pinned prompt.
export function show_prompt(feed, text) {
  const prompt = document.createElement("p");
  prompt.dataset.testid = "game-prompt";
  prompt.textContent = text;
  format_message(prompt);
  feed.replaceChildren(prompt);
  feed.scrollTop = 0;
  feed.classList.remove("game-feed--scrolled");
}

// Reactions are separate from the pinned stage prompt.
export function append_dialogue(dialog, line) {
  if (typeof line !== "string" || !line.trim()) return;

  const message = document.createElement("li");
  message.dataset.testid = "game-dialog-line";
  message.textContent = line;

  dialog.appendChild(message);
  dialog.scrollTop = dialog.scrollHeight;
}
