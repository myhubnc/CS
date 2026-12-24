# Video editor: how to run it

Three parts: `catalog.py` (look at footage), `render.py` (plan to video), and `studio/index.html`,
a private artifact where the owner tags and searches clips, prompts for storyboards and approves them.

- Studio artifact slug: `c158f523-db11-42c5-8e51-6222dae593e3` (use the claude-artifacts tools; needs db, assets, sample, downloads)
- Drive folder id: `1erRWnfh4VgG21EhF1DJ884UA9XufjE1P` ("Video Editor Footage", files up to 10 MB download privately through the Drive connector; bigger ones need link sharing + `gdown`)
- Containers are temporary: footage must be downloaded again each session. Never commit footage.

## "Add my new footage"
1. List the Drive folder (follow `nextPageToken`; same title and size means a repeat upload, use one) and `db_list` `clips`. New clips are Drive ids not yet in the db. Files named "inspo" are style
   references: study them, don't add them.
2. Download each as `footage/<Drive title>`: `download_file_content` saves files up to 10 MB to disk, `gdown <id>` handles
   bigger ones. If link sharing is off, ask the owner to turn it on for those; change sharing only when the owner says to
   (the connector can turn it on but not off).
3. `python3 catalog.py footage --transcribe`, then look at every contact sheet.
4. For each clip and each good moment, save a still (`ffmpeg -ss T -i FILE -frames:v 1 -vf scale=540:-2 x.jpg`) and
   `upload_asset` it. Thumbnails store the asset id.
5. `db_write` the clip, document id = Drive id. Reuse existing tags before inventing new ones; keep them lowercase.
   Cover people (described, never identified), place, activity, mood, light, shot type, and b-roll or talking.

`clips/{driveId}`: `{file, name, kind: talking|broll|voiceover|screen, duration, summary, tags[], moments[{in, out, what, thumb}], transcript[{in, out, text}], thumb, addedAt (ms)}`

`name` is a short readable title ("Steamy coffee pour"); the Drive file is never renamed. The owner edits `name`, `kind`,
`summary` and `tags` in the page: when updating an existing clip, never overwrite those.

After adding footage, remind the owner to tap "Recheck against my footage" on the Ideas tab.

`ideas/{id}`: `{title, idea, category, have[clip ids], film[{what, done}], createdAt}`, written by the page.

## "Make my approved videos"
1. `db_query` `projects` where `status` is `approved`. A project is already a valid render plan (extra fields are ignored).
2. Download the clips it uses. If `wordCaptions` is true, run `python3 catalog.py footage --transcribe` first and check the
   words for mistakes (names especially), fixing them in `catalog/catalog.json`. Save the project as `plans/<name>.json`, and run `render.py`. Look at frames of the result.
3. `upload_asset` the mp4 (32 MiB limit; re-encode smaller if needed), then update the project: `{status: "rendered", video: <asset id>}`.
   Pass `ifVersion`; if it changed meanwhile, read it again, since the owner may have edited it.

`projects/{id}`: `{title, prompt, style, length, missing, status: storyboard|approved|rendered, wordCaptions, clips[{id, file, in, out, text, why}], video, createdAt}`

Styles: `punchy`, `dreamy`, `talking`, plus two drawn by `overlay.py` from the owner's favorite references:
- `starry`: script title, giant stacked words, twinkling stars, clips that split open. Captions of 1 to 4 words.
- `passport`: boarding pass title, flipping arrivals board ("PLACE | WORD"), photo cards, stickers. For travel.
In both, the project `title` shows on the video. Clips may carry `sticker` and `photos` (see `render.py`).
After rendering, check that graphics never cover the owner's face or hair.
Mute background chatter in b-roll. Trending songs are best added in Instagram or TikTok when posting.

Never post to social media without the owner's explicit approval.
