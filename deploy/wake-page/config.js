/*
File: config.js
Description: Where the loading page sends its wake calls and players.
    Public URLs only; nothing here is secret.
Author(s): Tyler Black
*/

window.ROKOS_WAKE = {
  wakeUrl: "__WAKE_URL__",
  siteUrl: "__SITE_URL__",
  // About how long the server takes to wake, measured on the real VM.
  resumeSeconds: 45,
};
