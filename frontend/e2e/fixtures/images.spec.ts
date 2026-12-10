// The generated map files are what they are said to be: the browser reads each image at
// its stated size and in its stated format, and refuses the text file.
import { readFileSync } from "node:fs";

import type { Page } from "@playwright/test";

import { openWorkspace } from "../support/workspace";
import { expect, test, type FixtureImage } from "./images";

/** What the browser makes of a file's bytes: the image's size, or null when it is no image. */
async function decoded(page: Page, path: string): Promise<{ width: number; height: number } | null> {
  const base64 = readFileSync(path).toString("base64");
  return page.evaluate(async (text) => {
    const bytes = Uint8Array.from(atob(text), (character) => character.charCodeAt(0));
    try {
      const bitmap = await createImageBitmap(new Blob([bytes]));
      return { width: bitmap.width, height: bitmap.height };
    } catch {
      return null;
    }
  }, base64);
}

/** The first bytes of the file, as the letters they are in Latin-1. */
const start = (path: string, length: number): string => readFileSync(path).subarray(0, length).toString("latin1");

const size = ({ width, height }: FixtureImage) => ({ width, height });

test("the generated map files are images of the stated sizes and formats", async ({ page, images }) => {
  const settings = await openWorkspace(page);

  for (const image of [images.map2800x2100, images.map2000x1500, images.map1000x800]) {
    expect(start(image.path, 4), image.path).toBe("\x89PNG");
    expect(await decoded(page, image.path), image.path).toEqual(size(image));
  }
  expect(size(images.map2800x2100)).toEqual({ width: 2800, height: 2100 });

  expect(start(images.jpeg.path, 3)).toBe("\xff\xd8\xff");
  expect(await decoded(page, images.jpeg.path)).toEqual(size(images.jpeg));

  const webp = readFileSync(images.webp.path);
  expect(webp.subarray(0, 4).toString("latin1") + webp.subarray(8, 12).toString("latin1")).toBe("RIFFWEBP");
  expect(await decoded(page, images.webp.path)).toEqual(size(images.webp));

  const tooLarge = images.tooLarge(settings.max_image_dimension_px);
  expect(Math.max(tooLarge.width, tooLarge.height)).toBe(settings.max_image_dimension_px + 1);
  expect(await decoded(page, tooLarge.path)).toEqual(size(tooLarge));

  expect(start(images.gif.path, 6)).toBe("GIF89a");
  expect(await decoded(page, images.gif.path)).toEqual(size(images.gif));

  expect(images.textNamedPng.path).toMatch(/\.png$/);
  expect(await decoded(page, images.textNamedPng.path)).toBeNull();
});
