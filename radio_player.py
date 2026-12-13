"""Make the listening check work in a local, unzipped artifact."""

import base64
import html


def player(folder, script, rows, report, offset):
    def h(text):
        return html.escape(str(text))

    def track(name):
        p = folder / name
        if report["duration_s"] > 240:
            return name
        return "data:audio/mpeg;base64," + base64.b64encode(p.read_bytes()).decode("ascii")

    notes = {m["line"]: " ".join(m["notes"]) for m in report["listen"]}
    actors = list(dict.fromkeys(r["name"] for r in rows))
    lines = [x for scene in script["scenes"] for x in scene["lines"]]
    cues = []
    for r, line in zip(rows, lines):
        label = r["name"] + (" · anlatım" if r["mode"] == "narration" else "")
        note = notes.get(r["line"], "")
        approx = "≈ " if r["boundary"] == "tahmini" else ""
        cues.append(
            f'<button class="line" data-actor="{actors.index(r["name"])}" data-ms="{r["start_ms"]}" data-note="{int(bool(note))}">'
            f"<span>{approx}<time></time></span><div><b>{h(label)}</b> {h(line['text'])}"
            f"<em>{h(note)}</em></div></button>"
        )
    page = """<!doctype html><html lang="tr"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>KitapDuy Radyo • Dinleme</title><style>
*{box-sizing:border-box}body{background:#0f2126;color:#fff2d9;margin:0 auto;max-width:800px;padding:38px 16px 70px;font:16px/1.6 system-ui}
h1{font:normal clamp(34px,6vw,54px) Georgia;margin:12px 0}
small,em{color:#efbe76}small{letter-spacing:.13em}p{color:#c9d6db}
header{position:sticky;top:0;background:#0f2126;padding:13px 0}
button{cursor:pointer;font:inherit;border:0;color:inherit;background:transparent}
nav button{padding:9px 18px;border:1px solid #56817e;border-radius:30px;font-size:15px}
[aria-pressed=true]{background:#b9e7d4;color:#14312f}audio{margin-top:12px;width:100%;height:43px}
.jump{display:flex;flex-wrap:wrap;align-items:center;gap:6px;font-size:14px;color:#c9d6db}
.jump button{background:#1e4146;border-radius:7px;padding:6px 10px}.jump button:hover{background:#2c5960}
.line{display:grid;grid-template-columns:5.2rem 1fr;text-align:left;border-top:1px solid #305053;padding:16px 12px;width:100%;font:19px/1.6 Georgia;overflow-wrap:anywhere}
.line:hover,.line[aria-current=true]{background:#1c4245}.line[hidden]{display:none}
.line b,span,em{font:600 14px system-ui;color:#a7e7d1;display:block}span{color:#e2c48f;font-variant-numeric:tabular-nums}
em:not(:empty){color:#f2bc74;margin-top:8px}
@media(max-width:460px){.line{grid-template-columns:4.2rem 1fr;font-size:17px;padding:13px 6px}nav button{font-size:14px;padding:8px 12px}}
</style><small>KİTAPDUY RADYO TİYATROSU</small>"""
    approximate = " · Yaklaşık başlangıçlar ≈ ile işaretli." if any(r["boundary"] == "tahmini" for r in rows) else ""
    page += f"<h1>{h(script['title'])}</h1><p>{len(rows)} replik · Temel kayıtta {len(notes)} dinleme notu{approximate}</p>"
    page += """<header><nav><button id="mix" aria-pressed="true">Radyo kurgusu</button> <button id="base" aria-pressed="false">Temel kayıt</button></nav>
<audio controls preload="metadata"></audio><div class="jump">Sıradaki replik"""
    page += "".join(f'<button data-role="{i}">{h(name)}</button>' for i, name in enumerate(actors))
    if notes:
        page += '<button id="next-note">Dinleme notu</button>'
    page += "</div></header>" + "".join(cues)
    page += f'<script>const lead={offset},files=["{track("pilot.mp3")}","{track("radyo.mp3")}"];'
    page += """
const audio=document.querySelector('audio'),cues=[...document.querySelectorAll('.line')],buttons=['base','mix'].map(k=>document.getElementById(k));
let mode=1,waiting=false,seek=0,resume=false;
const start=b=>(Number(b.dataset.ms)+lead*mode)/1000;
function mark(){
 const current=cues.filter(b=>start(b)<=audio.currentTime+.005).pop();
 cues.forEach(b=>b.setAttribute('aria-current',String(b===current)));
}
function choose(m){
 if(!waiting){seek=audio.currentTime===0?0:Math.max(0,audio.currentTime-mode*lead/1000+m*lead/1000);resume=!audio.paused}
 waiting=true;audio.pause();mode=m;
 buttons.forEach((b,i)=>b.setAttribute('aria-pressed',String(i===m)));
 cues.forEach(b=>{const s=Math.floor(start(b));b.querySelector('time').textContent=[Math.floor(s/60),s%60].map(t=>String(t).padStart(2,'0')).join(':')});
 audio.onloadedmetadata=()=>{waiting=false;audio.currentTime=Math.min(seek,audio.duration);mark();if(resume)audio.play().catch(()=>{})};
 audio.src=files[m];audio.load();
}
buttons.forEach((b,i)=>b.onclick=()=>{if(mode!==i&&!waiting)choose(i)});
cues.forEach(b=>b.onclick=()=>{seek=start(b);resume=true;if(!waiting){audio.currentTime=seek;audio.play().catch(()=>{});mark()}});
document.querySelectorAll('.jump button').forEach(b=>b.onclick=()=>{
 const list=cues.filter(c=>b.id==='next-note'?c.dataset.note==='1':c.dataset.actor===b.dataset.role);
 const t=waiting?seek:audio.currentTime;
 const line=list.find(c=>start(c)>t+.08)||list[0];
 line.click();
 const head=document.querySelector('header').getBoundingClientRect().bottom;
 const box=line.getBoundingClientRect();
 if(box.top<head||box.bottom>innerHeight) window.scrollBy(0,box.top-head-10)
});
audio.addEventListener('timeupdate',mark);audio.addEventListener('seeked',mark);choose(1);
</script></html>"""
    (folder / "dinle.html").write_text(page, encoding="utf-8")
