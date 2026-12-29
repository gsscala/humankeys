// Draw og.png from og.html, and the other sizes of the icon from favicon.svg.
//
//     node site/dev/make_images.mjs

import { writeFile } from "node:fs/promises";
import { launch, serve, wait } from "./browser.mjs";

const site = await serve();
const browser = await launch();
const save = (name, image) => writeFile(new URL(`../assets/${name}`, import.meta.url), image);

const card = await browser.open(`${site.url}dev/og.html`, { width: 1200, height: 630 });
await wait(1000);
await save("og.png", await card.shoot());
for (const [name, size] of [["favicon.png", 48], ["apple-touch-icon.png", 180]]) {
  const icon = await browser.open(`${site.url}assets/favicon.svg`, { width: size, height: size });
  await save(name, await icon.shoot());
}
await browser.close();
site.close();
