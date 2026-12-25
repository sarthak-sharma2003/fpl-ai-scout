/** Keeps a one-line headline as wide as the box around it. It sets --fit, the
 * font size in px that fills the box, and the stylesheet decides what to do
 * with it. Returns the clean-up. */
export function fit(text: HTMLElement): () => void {
  const box = text.parentElement!;
  const run = () => {
    const style = getComputedStyle(box);
    const room = box.clientWidth - parseFloat(style.paddingLeft) - parseFloat(style.paddingRight);
    const perPx = text.offsetWidth / parseFloat(getComputedStyle(text).fontSize);
    if (perPx > 0) box.style.setProperty('--fit', (room / perPx).toFixed(1));
  };
  run();
  document.fonts.load('900 100px "Sofia Sans Extra Condensed"').then(run, () => {});
  const watch = new ResizeObserver(run);
  watch.observe(box);
  return () => watch.disconnect();
}

/** How many letters the longest unbreakable part of a name has. A hyphen stays
 * on the line it ends, so "Dewsbury-Hall" is 9. */
export const longestWord = (name: string): number =>
  Math.max(...name.replace(/-/g, '- ').split(' ').map((part) => part.length));
