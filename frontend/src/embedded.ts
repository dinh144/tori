import "./embedded.css";

/** True inside the Android app, which shows its own title and Back button above the page. entryPage in WebScreen.kt sets the mark. */
export const embedded = (() => {
  try { return sessionStorage.getItem("tori-embedded") === "android"; } catch { return false; }
})();
