# Import inspection snapshots

As Operator Alice, open **Connectors → + Add connector → Inspection media**. Choose a frame set or short clip, the string asset, and the view role, module IDs, and target region for each selected view. ROI coordinates use left, top, right and bottom pixel bounds with the origin at the upper left. Coordinates apply to the decoded dimensions. Enter the capture civil time with an explicit UTC offset and the conditions you have. Leave unknown values blank.

Save the connector disabled. Use **Test** to upload the local files and preview the selected frames. Under **Agent access**, select the mapped string and **Field Ops Manager · Operator Alice**, then enable the connector. Select the string or its case in the farm workspace to see the imported evidence. In the Field Ops Manager DM, select up to four frames and ask for an observation. You can link that question to an existing case that covers the string. The selected-frame tool reads only those attachments. Disable or remove the source, or change its access, to withdraw the associated permissions.

| Limit | Supported input |
| --- | --- |
| JPEG | One to four distinct RGB or colorized IR wide/detail roles. Files must decode as upright RGB or grayscale JPEG. Each file is at most 512 KiB. |
| Video | One YUV4MPEG2 (.y4m) clip, up to 6 MiB, at 4 fps. Use progressive, square pixels and limited-range 8-bit 4:2:0 centered chroma. Dimensions must be even. The clip may contain up to 16 frames (four seconds). |
| Frame size and selection | Up to 960 × 544 (522,240 pixels) per frame. Choose up to four distinct RGB video offsets on the 250 ms grid, from 0 through 3,750 ms and within the clip. |
| Time and retention | Upload body deadline of 10 seconds. Decode deadline of two seconds across the selected frames. A workspace retains up to 64 MiB of import artifacts, including historical revisions. |

All upload decoding runs in the backend using the project's locked Pillow dependency on macOS, Windows and Linux. The video reader validates the fixed header and all frame boundaries, then converts only selected offsets to JPEG. Its pixel work is bounded by the limits above, and it checks the deadline before and after each conversion. The application starts no decoder process. For optional clip preparation, install FFmpeg separately for your platform and run this command with a local input.

```sh
ffmpeg -i input.mp4 -t 4 -vf "fps=4,scale=480:320:out_range=limited,format=yuv420p,setsar=1" -an -f yuv4mpegpipe inspection.y4m
```

The original clip is available from the scoped gallery and the selected JPEGs retain their source-relative offsets. The preview and model selection use the same saved bytes. The connector records the declared time, conditions, role and ROI separately from its test time and the conversation's replay time. Each mapping is operator-declared. Supported images carry unavailable radiometry, null temperatures and no healthy reference. Wide, detail, RGB and IR images can be supplied independently. Cross-view alignment stays unverified.

An imported snapshot is evidence for a visual observation. It cannot run a job, create a new drone capture or establish a physical fault, service result or recovery. Reset starts a new replay and clears the old conversation's live authority. The source and its authorized immutable snapshots can be selected again in the new replay.
