## prepare

```
reel be1d9d46d9 (fb 1658502992165815), source host scontent-ord5-1.xx.fbcdn.net
downloaded 1454825 bytes
orig.mp4:
    codec_name=h264, profile=High, codec_type=video, width=720, height=1280, pix_fmt=yuv420p, level=31, field_order=progressive, r_frame_rate=30/1, bit_rate=287534
    codec_name=aac, profile=HE-AAC, codec_type=audio, sample_rate=48000, channels=2, r_frame_rate=0/0, bit_rate=42056
    format: format_name=mov,mp4,m4a,3gp,3g2,mj2, duration=34.686708, size=1454825, bit_rate=335534
plain.mp4:
    codec_name=h264, profile=Main, codec_type=video, width=1080, height=1920, pix_fmt=yuv420p, level=40, field_order=progressive, r_frame_rate=30/1, bit_rate=522800
    codec_name=aac, profile=LC, codec_type=audio, sample_rate=44100, channels=2, r_frame_rate=0/0, bit_rate=112151
    format: format_name=mov,mp4,m4a,3gp,3g2,mj2, duration=34.600000, size=2785205, bit_rate=643978
```

## test

```
instagram account found: True
raw robots.txt: HTTP 404
raw orig.mp4: HTTP 206, type=application/octet-stream, range=bytes 0-1/1454825, accept-ranges=bytes, length=2
raw plain.mp4: HTTP 206, type=application/octet-stream, range=bytes 0-1/2785205, accept-ranges=bytes, length=2
control sample: HTTP 403
T1 control sample, video_url  [6s]
    container made (no uri)
    status: {"id": "17957146683091047", "status": "Error: Media upload has failed with error code 2207076", "status_code": "ERROR"}
T2 Facebook address, video_url  [6s]
    container made (no uri)
    status: {"id": "17957146671091047", "status": "Error: Media upload has failed with error code 2207076", "status_code": "ERROR"}
T3 raw GitHub address of the Facebook copy, video_url  [28s]
    container made (no uri)
    status: {"id": "17957146692091047", "status": "Finished: Media has been uploaded and it is ready to be published.", "status_code": "FINISHED"}
T4 raw GitHub address of the plain copy, video_url  [43s]
    container made (no uri)
    status: {"id": "17957146686091047", "status": "Finished: Media has been uploaded and it is ready to be published.", "status_code": "FINISHED"}
T5 resumable, file bytes of the Facebook copy  [21s]
    container made (uri given)
    upload: {"success": true, "message": "Upload Successful."}
    status: {"id": "17957146674091047", "status": "Finished: Media has been uploaded and it is ready to be published.", "status_code": "FINISHED"}
T6 resumable, file bytes of the plain copy  [157s]
    container made (uri given)
    upload: failed: HTTP 400
    status: {"id": "17957146677091047", "status": "In Progress: Media is still being processed.", "status_code": "IN_PROGRESS"}
T7 resumable, file_url = Facebook address  [126s]
    container made (uri given)
    upload: failed: HTTP 422
    status: {"id": "17957146680091047", "status": "In Progress: Media is still being processed.", "status_code": "IN_PROGRESS"}
T8 resumable, file_url = raw GitHub address of the plain copy  [158s]
    container made (uri given)
    upload: failed: HTTP 400
    status: {"id": "17957146689091047", "status": "In Progress: Media is still being processed.", "status_code": "IN_PROGRESS"}
```

