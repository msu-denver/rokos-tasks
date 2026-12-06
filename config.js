/*
File: config.js
Description: Where the loading page sends its wake calls and players.
    Public URLs only; nothing here is secret.
Author(s): Tyler Black
*/

window.ROKOS_WAKE = {
  wakeUrl: "https://rokos-wake-31fd14.azurewebsites.net/api/wake",
  siteUrl: "https://rokos-tasks.northcentralus.cloudapp.azure.com",
  // Time constant for the VM's part of the bar. Measured 2026-12-06: the
  // VM runs 17 s after the wake call and the game answers at 40 s.
  resumeSeconds: 15,
};
