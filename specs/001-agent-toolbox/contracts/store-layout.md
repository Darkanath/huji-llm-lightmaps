# Store Layout Contract

**Contract version**: 0.1.0

The store is one Docker volume, declared in `compose.yaml` as `lightmap-data` and mounted at
`/data` in every container that uses it. It is the only state shared between the toolbox and
other containers. Containers share this layout, not code: each implements it independently.

## Layout

```text
/data/
├── images/
│   └── img-<16 hex>.<ext>       # ext is png, jpg or webp, matching the file's real type
└── documents/
    └── doc-<16 hex>.dd2vtt
```

## Identifiers

- An identifier is the prefix (`img-` or `doc-`) followed by the first 16 hexadecimal digits,
  in lower case, of the SHA-256 of the file's bytes.
- The identifier does not include the extension.
- The same bytes always have the same identifier. Storing a file that is already present
  changes nothing.

## Writing a file

1. Compute the identifier from the bytes.
2. If a file with that identifier exists, stop: it is already stored.
3. Write the bytes to `<directory>/.tmp-<random>` in the same directory.
4. Rename it to its final name. The rename is atomic, so a reader never sees half a file.

## Reading a file

- Look for `<identifier>.*` in the directory for that prefix. There is exactly one match or
  none.
- A reader may check the bytes against the identifier and must treat a mismatch as a missing
  file.

## Rules

- Files are never modified or overwritten after they are written.
- The toolbox writes derived images (crops, overlays) as PNG, and documents as `.dd2vtt`.
- The original map is stored by whichever container receives the upload, unchanged, with the
  extension of its real type.
- Limits: an image is at most 8192 pixels on its longer side. The toolbox rejects larger ones
  when asked to read them.
- Removing old files is outside this contract version. No container may delete a file another
  might still reference.

## Who uses it

| Container | Reads | Writes |
|-----------|-------|--------|
| Toolbox (this feature) | Images, documents | Derived images, documents |
| Agent service (later feature) | Images to show a model, documents to offer for download | Original uploads |
