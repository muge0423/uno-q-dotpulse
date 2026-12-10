import json, pathlib, subprocess, hashlib
from PIL import Image, ImageDraw, ImageFont
from cdp_capture import ROOT,MEDIA,WORK
DEL=ROOT/"deliverables"; mp4=DEL/"專題示範影片.mp4"; log=json.loads((MEDIA/"real-capture.json").read_text(encoding="utf-8"))
jobs=log.get("jobs",[]); db=next((x for x in jobs if x["kind"]=="demo"),{})
success_count=sum(1 for _,_,s,*_ in log["actions"] if s=="ok")
offline={"scope":"Actual isolated recording browser; external network denied at CDP Fetch. Entire machine not disconnected. HTTP backend used the existing USB ADB forward.","origin":"http://127.0.0.1:8770","non_loopback_attempts":len(log["offline"]["denied_non_loopback"]),"non_loopback_allowed":0,"requests":log["offline"],"job":db,"demo_complete":(db.get("result") or {}).get("completed",False),"readbacks":log.get("readbacks",[]),"actions_success":success_count,"actions_total":len(log["actions"]),"failed_actions":[a for a in log["actions"] if a[2]!="ok"]}
(MEDIA/"offline-demo.json").write_text(json.dumps(offline,ensure_ascii=False,indent=2),encoding="utf-8")
cmd=["ffprobe","-v","error","-show_entries","stream=index,codec_name,codec_type,width,height,pix_fmt,nb_frames,r_frame_rate:format=duration,size","-of","json",str(mp4)]
info=json.loads(subprocess.check_output(cmd))
decode=subprocess.run(["ffmpeg","-v","error","-nostdin","-i",str(mp4),"-f","null","-"],capture_output=True,check=True)
assert len(info["streams"])==1 and info["streams"][0]["codec_name"]=="h264"
assert 90<=float(info["format"]["duration"])<=150
assert float(info["format"]["duration"])==113 and info["streams"][0]["pix_fmt"]=="yuv420p"
at=[3,8,15,22,27,32,36,41,46,50,53,57,65,71,76,83,91,98,106,111]
out=Image.new("RGB",(4*360,5*225),"#132e30");d=ImageDraw.Draw(out)
thumbs=WORK/"qa";thumbs.mkdir(exist_ok=True)
for i,t in enumerate(at):
    thumb=thumbs/f"frame-{t:03d}.jpg"
    subprocess.run(["ffmpeg","-nostdin","-v","error","-y","-ss",str(t),"-i",str(mp4),"-frames:v","1","-vf","scale=360:-1",str(thumb)],check=True)
    im=Image.open(thumb).convert("RGB"); x=(i%4)*360; y=(i//4)*225;out.paste(im,(x,y));d.text((x+8,y+204),f"{t//60:02d}:{t%60:02d}",fill="#d0f59e")
out.save(MEDIA/"video-contact-sheet.jpg",quality=90)
qa={"ffprobe":info,"full_decode_exit":decode.returncode,"full_decode_errorlog":decode.stderr.decode(errors="replace"),"captured_browser_frame_count":len(log["frames"]),"captured_elapsed_s":log["elapsed"],"visual_contact_seconds":at,"real_insert_marker_s":[41,47],"caption_track":"Burned-in zh-Hant and separate .srt; no audio track per brief.","files":{}}
for n in ("介紹影片腳本.md","專題示範字幕.srt","專題示範影片.mp4"):
    data=(DEL/n).read_bytes();qa["files"][n]={"bytes":len(data),"sha256":hashlib.sha256(data).hexdigest()}
(MEDIA/"video-qa.json").write_text(json.dumps(qa,ensure_ascii=False,indent=2),encoding="utf-8")
print(json.dumps({"duration":info["format"]["duration"],"nframes":info["streams"][0]["nb_frames"],"size":info["format"]["size"],"actions":[success_count,len(log["actions"])],"demo":offline["demo_complete"]},ensure_ascii=True))

