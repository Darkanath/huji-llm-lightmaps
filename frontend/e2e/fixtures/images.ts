// The files the story tests load as maps, made when a test first asks for them: nothing
// binary is committed, and nothing is needed that is not already installed.
//
// PNG files are written here, by hand: one plain colour, compressed with Node's zlib. JPEG
// and WebP files are drawn on a canvas in the test's own browser and encoded by it. The
// files go into a new folder under the system's temporary folder, removed when the worker
// ends.
import { mkdtempSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { crc32, deflateSync } from "node:zlib";

import type { Browser } from "@playwright/test";

import { test as base } from "../support/workspace";

type Colour = readonly [red: number, green: number, blue: number];

/** The sizes of the spec's examples (spec.md, User Story 2), in pixels. */
const SIZES = {
  /** 40 columns give 70 px cells and 30 rows: the exact fit of the examples. */
  map2800x2100: [2800, 2100],
  map2000x1500: [2000, 1500],
  /** Wider than tall, and not in the proportion of the two above. */
  map1000x800: [1000, 800],
} as const;

/** The size of the files whose size does not matter to the test. */
const SMALL = [400, 300] as const;
/** The shorter side of the image that is too large on its longer side. */
const NARROW = 16;

const COLOUR: Colour = [96, 112, 128];

function chunk(type: string, data: Buffer): Buffer {
  const body = Buffer.concat([Buffer.from(type, "latin1"), data]);
  const length = Buffer.alloc(4);
  length.writeUInt32BE(data.length);
  const check = Buffer.alloc(4);
  check.writeUInt32BE(crc32(body));
  return Buffer.concat([length, body, check]);
}

/** A PNG file of one colour: 8 bits a channel, no transparency, no interlacing. */
export function plainPng(width: number, height: number, colour: Colour = COLOUR): Buffer {
  const header = Buffer.alloc(13);
  header.writeUInt32BE(width, 0);
  header.writeUInt32BE(height, 4);
  header.set([8, 2, 0, 0, 0], 8); // bit depth, colour type "RGB", compression, filter, interlace

  // Each row: one byte for its filter (none), then the pixels.
  const row = Buffer.alloc(1 + width * 3);
  for (let x = 0; x < width; x += 1) row.set(colour, 1 + x * 3);
  const rows = Buffer.alloc(row.length * height);
  for (let y = 0; y < height; y += 1) row.copy(rows, y * row.length);

  return Buffer.concat([
    Buffer.from([0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a]),
    chunk("IHDR", header),
    chunk("IDAT", deflateSync(rows)),
    chunk("IEND", Buffer.alloc(0)),
  ]);
}

/**
 * A GIF image of one pixel, written out byte by byte: the header and the size, a table of
 * two colours, one frame, its one pixel compressed, and the end mark.
 */
function onePixelGif(): Buffer {
  return Buffer.concat([
    Buffer.from("GIF89a", "latin1"),
    Buffer.from([0x01, 0x00, 0x01, 0x00, 0x80, 0x00, 0x00]), // 1 by 1, a table of two colours
    Buffer.from([...COLOUR, 0xff, 0xff, 0xff]),
    Buffer.from([0x2c, 0x00, 0x00, 0x00, 0x00, 0x01, 0x00, 0x01, 0x00, 0x00]), // the frame
    Buffer.from([0x02, 0x02, 0x44, 0x01, 0x00]), // its pixel: the first colour
    Buffer.from([0x3b]),
  ]);
}

/** A plain image encoded by the browser in the format of the media type given. */
async function encodedByBrowser(browser: Browser, mediaType: string, colour: Colour): Promise<Buffer> {
  const page = await browser.newPage();
  try {
    const encoded = await page.evaluate(
      ({ width, height, type, fill }) => {
        const canvas = document.createElement("canvas");
        canvas.width = width;
        canvas.height = height;
        const drawing = canvas.getContext("2d");
        if (drawing === null) throw new Error("no 2d canvas");
        drawing.fillStyle = fill;
        drawing.fillRect(0, 0, width, height);
        return canvas.toDataURL(type);
      },
      { width: SMALL[0], height: SMALL[1], type: mediaType, fill: `rgb(${colour.join(",")})` },
    );
    const prefix = `data:${mediaType};base64,`;
    // A browser that cannot encode the format answers with a PNG instead.
    if (!encoded.startsWith(prefix)) throw new Error(`The browser did not encode ${mediaType}.`);
    return Buffer.from(encoded.slice(prefix.length), "base64");
  } finally {
    await page.close();
  }
}

/** One generated file: where it is, and the size of its image. */
export type FixtureImage = { readonly path: string; readonly width: number; readonly height: number };

export type FixtureImages = { readonly [name in keyof typeof SIZES]: FixtureImage } & {
  /** A JPEG and a WebP image, each small. */
  readonly jpeg: FixtureImage;
  readonly webp: FixtureImage;
  /**
   * A real image in a format the committed configuration does not accept (GIF). A test
   * that uses it checks first that the settings the page loaded do not list it.
   */
  readonly gif: FixtureImage;
  /** A file named as a PNG that holds text. */
  readonly textNamedPng: { readonly path: string };
  /**
   * A PNG one pixel longer on its longer side than the limit given. The limit is the one
   * of the settings the page loaded (`max_image_dimension_px`), never a number in a test.
   */
  tooLarge(maxImageDimensionPx: number): FixtureImage;
  /**
   * A square PNG whose sides are exactly the limit given: the largest image a map can be.
   * The limit is the one of the settings the page loaded, as for `tooLarge`. Made once for
   * each limit: of one colour, it is a small file however many pixels it holds.
   */
  atLimit(maxImageDimensionPx: number): FixtureImage;
};

/**
 * `test` with `images`, the generated files, made once for each worker. Story tests that
 * load a map import `test` from here in place of the one in support/workspace.
 */
export const test = base.extend<object, { images: FixtureImages }>({
  images: [
    // Named `provide`, not `use`: the linter takes `use` for React's.
    async ({ browser }, provide) => {
      const dir = mkdtempSync(join(tmpdir(), "lightmaps-e2e-"));
      const write = (name: string, bytes: Buffer | string, width: number, height: number): FixtureImage => {
        const path = join(dir, name);
        writeFileSync(path, bytes);
        return { path, width, height };
      };
      const png = ([width, height]: readonly [number, number]): FixtureImage =>
        write(`map-${width}x${height}.png`, plainPng(width, height), width, height);

      const atLimit = new Map<number, FixtureImage>();

      try {
        await provide({
          map2800x2100: png(SIZES.map2800x2100),
          map2000x1500: png(SIZES.map2000x1500),
          map1000x800: png(SIZES.map1000x800),
          jpeg: write("map.jpg", await encodedByBrowser(browser, "image/jpeg", COLOUR), ...SMALL),
          webp: write("map.webp", await encodedByBrowser(browser, "image/webp", COLOUR), ...SMALL),
          gif: write("map.gif", onePixelGif(), 1, 1),
          textNamedPng: write("not-an-image.png", "This file is text, whatever its name says.\n", 0, 0),
          tooLarge: (max) => png([max + 1, NARROW]),
          atLimit: (max) => {
            const made = atLimit.get(max) ?? png([max, max]);
            atLimit.set(max, made);
            return made;
          },
        });
      } finally {
        rmSync(dir, { recursive: true, force: true });
      }
    },
    { scope: "worker" },
  ],
});

export { expect } from "../support/workspace";
