# Render a chaptered score

The included score worker takes engraved pages, timed rectangles, an integer frame rate and a continuous 48 kHz stereo album. A new script can supply this layout, drive another notation engine or render a different visualization directly. To feed MIDI performances to this worker, engrave the pages and export separate note-head masks and cursor positions. Keep expressive timing in the performance map so small tempo fluctuations need no printed tempo marks.

## Build a small album

A C++17 compiler, Make, pkg-config, libpng and x264 headers are required. Run from the production directory with the [editable link and `KIT` path](../README.md#call-the-library-from-another-project). See [platform constraints](platforms.md).

```sh
make -C "$KIT" score
python "$KIT/scripts/score_example.py" build/pages
vnkit recital build/pages/album.json build/concert --cache build/score-cache
```

Open `build/concert/album.mp4`. Each generated page has its own heading. The player receives one chapter per entry. For custom music, engrave the title into the first page and set the corresponding chapter title in the manifest.

```json
{
  "audio": "album.wav",
  "tracks": [
    { "title": "01 Lanterns", "sync": "song-1/sync.txt" },
    { "title": "02 Echo", "sync": "song-2/sync.txt" }
  ]
}
```

List songs in playback order and use paths relative to the album file. Chapters share width, height and frame rate. The audio length must be `Clock(fps).sample(sum(track_frames))`. Keep tails and gaps in the continuous soundtrack and count them in the corresponding video durations.

## Prepare a song directory

Name page images `00.png`, `01.png` and so on. Pair each with `00h.png`, `01h.png` and so on. Each pair uses the full frame dimensions. Render grayscale notation on white and a separate black-on-white note-head mask. Only note-head pixels within active rectangles receive the color change.

Use space-separated numbers in `sync.txt`. The following rows define a complete three-frame example.

```text
640 360 30 3 1
0 0 3 1
0 3 116 202 136 217
120 120 237 13
123 120 237 13
126 120 237 13
```

| Row type | Fields                                                                   |
| -------- | ------------------------------------------------------------------------ |
| Header   | Width, height, integer fps, total frames, page count                     |
| Page     | Zero-based page number, first frame, exclusive end, note rectangle count |
| Note     | First frame, exclusive end, left, top, right, bottom                     |
| Cursor   | Center X, top, bottom, width                                             |

Use even dimensions in [32, 8192]. Frame numbers are absolute within each song. Start at page 0 and frame 0. Keep page intervals contiguous. Write a page header followed by its note rows. After all pages, write one cursor row per frame up to the exclusive end of the final page. Coordinates use pixels measured from the top left. A trailing interval holds the final page as the cursor fades out.

## Handle long renders

[native/score.cpp](../native/score.cpp) keeps the static page in YUV420p. Each frame restores rectangles touched by the previous cursor and note heads, then marks changed macroblocks for x264. The encoder uses closed, independently decodable starts for successive songs.

[score.py](../vnkit/score.py) runs up to `--jobs` simultaneous song workers, with two encoder threads each. Pick a smaller job count on memory-constrained hosts. The optional cache key includes the renderer binary, its fixed settings, the sync data, pages and masks. Titles and audio are applied during muxing. Reuse the cache for a new mix and choose a fresh output folder. The album report lists chapter boundaries and cache hits.

To inspect just one passage, `"$KIT/build/score" build/pages/song-1 build/passage.h264 2 15 10 20` encodes 20 frames from frame 10 using two threads and QP 15. This is a silent Annex B stream. The full `vnkit recital` command delivers the MP4 with sound and chapters.
