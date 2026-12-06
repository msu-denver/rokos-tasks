/*
File: config.js
Description: Where the loading page sends its wake calls and players.
    Public URLs only; nothing here is secret.
Author(s): Tyler Black
*/

window.ROKOS_WAKE = {
  wakeUrl: "https://rokos-wake-31fd14.azurewebsites.net/api/wake",
  siteUrl: "https://rokos-tasks.northcentralus.cloudapp.azure.com",
  // About how long the server takes to wake, measured on the real VM.
  resumeSeconds: 45,
};
