# video-gen

**Status: EMPTY** — interface only, no implementation. (No merging before live testing finishes, per the owner's rule.)

## Purpose

Prompt/script → provider job → poll → MP4 file + captions.

## Source #1

**open-design** — `skills/remotion/` + `skills/sora/` + `skills/venice-video/` +
`skills/video-hyperframes/` + `executeGenerateVideo`; H24 43/50; Apache-2.0, CODE.

**No live-proven video generation anywhere.** Voiceover sync is a separate glue
module (TTS + this one), shipped nowhere.

## Owns

Prompt → job → file + captions.

## Talks to (via kernel)

Video provider, file store.

## Interface

- Tools: `video.generate`
- Topics: `video.job-started`, `video.ready`
