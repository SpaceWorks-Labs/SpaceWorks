/** Turns delight on, as a deployment does. Pair with `wokuOff`, which restores the build default. */
export const wokuOn = () => { window.__TENANT__ = { uiDelightEnabled: true }; };
export const wokuOff = () => { delete window.__TENANT__; };
/** Every Woku on the screen, by pose. A screen may hold one at most. */
export const wokus = () => [...document.querySelectorAll("[data-woku]")].map(node => node.getAttribute("data-woku"));
