/**
 * The reader's theme, applied before the first paint. This module has no React in it,
 * so the document's layout (a server component, drawn at build time) can import it;
 * theme.ts keeps the choice afterwards.
 */
export const THEME_KEY = "friis.theme";

/** Run in the document's head: a dark page never flashes light, and the reverse. */
export const THEME_SCRIPT = `try{var t=localStorage.getItem(${JSON.stringify(THEME_KEY)});if(t==="light"||t==="dark")document.documentElement.dataset.theme=t}catch(e){}`;
