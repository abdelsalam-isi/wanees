# image-gen

**Status: EMPTY** — interface only, no implementation. (No merging before live testing finishes, per the owner's rule.)

## Purpose

Description → provider call → image file (PNG/WebP) + optional edit/upscale.

## Source #1

**open-design** — `skills/imagen/` + `skills/fal-generate/` +
`skills/venice-image-generate/` + `executeGenerateImage`; H51 43/50; Apache-2.0,
CODE.

## Owns

Description → file + edit/upscale.

## Talks to (via kernel)

Image provider, file store, studio preview.

## Never owns

Prompt policy, chat surface.

## Interface

- Tools: `image.generate` / `image.edit`
- Topics: `image.ready`
