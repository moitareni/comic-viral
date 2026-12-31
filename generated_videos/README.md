# Generated Videos

Finished videos are automatically published here by `render_video.py`.

Each run creates a dated folder and increments the version (`v1`, `v2`, `v3`, ...) so previous renders are never overwritten:

```text
generated_videos/
└── <Comic Title> - YYYY-MM-DD/
    └── v1/
        ├── final_short.mp4
        ├── thumbnail.png
        ├── 07_publish_pack.md
        └── qa_contact_sheet.png
```

Contents inside this folder are ignored by Git except for this `README.md`.
