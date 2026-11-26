// Everything the animation library can do to an element: animate it in and out, and
// move it between two places on the page (the marker under the open screen's name).
// It is the large part of the library. ui/motion.tsx asks for this file after the page
// is shown, so the first load carries only the small components that wait for it.
export { domMax as default } from "motion/react";
