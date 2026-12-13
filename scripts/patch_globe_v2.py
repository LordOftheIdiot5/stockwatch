"""V2-1 Earth patch for intelligence-map/globe.js (identical in nordl.dev and stockwatch).

1. Premultiplied alpha: the glow outside the sphere was written as unpremultiplied colour, which some GPUs
   composite as an opaque bright-blue panel. Output is now premultiplied and transparent beyond the halo.
2. Real sun: day/night from the current sub-solar point (same formula as live/earth.js), with NASA VIIRS
   Black Marble 2016 night lights (night.webp). The night side keeps 30% of the day image so overlays read.
3. Thinner, softer atmosphere rim and halo.
Also appends the V2 map.css block (space backdrop, quieter controls, two mobile fixes).
Idempotent. Called by scripts/prepare_intelligence_map.py after each package import.
Usage: python scripts/patch_globe_v2.py intelligence-map
"""
import sys
from pathlib import Path

MARK = "/* NORDL-V2-EARTH */"
CSS = '\n/* NORDL-V2-EARTH (visual standard v2, 13 Dec 2026): deep-space backdrop with a static star field behind the\n   globe, and quieter controls. Stars are decoration only, not data. */\n.mapwrap.globe-mode{background:radial-gradient(ellipse at 50% 58%,#0c1f36 0%,#071222 46%,#03070f 100%)}\n.mapwrap #globeStage::before{content:"";position:absolute;inset:0;pointer-events:none;opacity:.6;\nbackground-image:radial-gradient(1px 1px at 23px 31px,#dbeaff 50%,transparent 51%),radial-gradient(1px 1px at 141px 83px,#fff 50%,transparent 51%),\nradial-gradient(1.4px 1.4px at 92px 152px,#bcd6ff 50%,transparent 51%),radial-gradient(1px 1px at 213px 191px,#fff 50%,transparent 51%),\nradial-gradient(1px 1px at 262px 44px,#a9c8ff 50%,transparent 51%),radial-gradient(1.2px 1.2px at 177px 128px,#fff3dc 50%,transparent 51%),\nradial-gradient(1px 1px at 58px 207px,#dbeaff 50%,transparent 51%),radial-gradient(1px 1px at 289px 163px,#fff 50%,transparent 51%);\nbackground-size:310px 230px}\n.mapwrap #globeStage::after{content:"";position:absolute;inset:0;pointer-events:none;opacity:.35;\nbackground-image:radial-gradient(1px 1px at 61px 12px,#fff 50%,transparent 51%),radial-gradient(1px 1px at 187px 97px,#cfe2ff 50%,transparent 51%),\nradial-gradient(1px 1px at 113px 171px,#fff 50%,transparent 51%);background-size:233px 197px;background-position:40px 70px}\n.mapwrap #globeStage canvas,.mapwrap #globeOverlay{z-index:1}\n.toolbar #basemap:disabled,.toolbar #peers:disabled{display:none}\n.v11-marker-note{font-size:10px;opacity:.72}\n.embed .flow-controls .flow-note{display:none}\n.globe-caption{text-shadow:0 1px 6px #000,0 0 2px #000}\n.globe-mode .controls{top:auto;align-items:flex-end}\n@media(max-width:720px){.home .toolbar .searchwrap{flex:1 1 100%}}\n'

folder = Path(sys.argv[1])
css_path = folder / "map.css"
if MARK.strip("/* ") not in css_path.read_text(encoding="utf-8"):
    with css_path.open("a", encoding="utf-8", newline="") as f:
        f.write(CSS)
p = folder / "globe.js"
s = p.read_text(encoding="utf-8")
if MARK in s:
    print("globe.js already patched")
    sys.exit(0)


def sub(old, new, count=1):
    global s
    assert s.count(old) == count, (old[:80], s.count(old))
    s = s.replace(old, new)


# 1. night texture + sun position helpers next to the day texture
sub("const img=new Image();img.src=window.NORDL_GLOBE_TEXTURE||'globe-texture.webp';",
    "const img=new Image();img.src=window.NORDL_GLOBE_TEXTURE||'globe-texture.webp';\n"
    + MARK + " // real sun position (UTC) + NASA VIIRS Black Marble 2016 night lights; see README\n"
    "const nightImg=new Image();nightImg.src=window.NORDL_GLOBE_NIGHT||'night.webp';let nightTex=null,hasNight=0;\n"
    "function subsolar(date){const t=date.getTime()/864e5+2440587.5-2451545,g=(357.529+.98560028*t)*D,q=280.459+.98564736*t,"
    "L=(q+1.915*Math.sin(g)+.02*Math.sin(2*g))*D,e=(23.439-3.6e-7*t)*D,dec=Math.asin(Math.sin(e)*Math.sin(L)),"
    "ra=Math.atan2(Math.cos(e)*Math.sin(L),Math.cos(L)),gmst=(((18.697374558+24.06570982441908*t)%24+24)%24)*15*D,"
    "lo=Math.atan2(Math.sin(ra-gmst),Math.cos(ra-gmst));return {lon:lo/D,lat:dec/D}}\n"
    "function uploadNight(){if(!gl||!nightImg.complete||!nightImg.naturalWidth||hasNight)return;gl.activeTexture(gl.TEXTURE1);"
    "gl.bindTexture(gl.TEXTURE_2D,nightTex);gl.texImage2D(gl.TEXTURE_2D,0,gl.RGBA,gl.RGBA,gl.UNSIGNED_BYTE,nightImg);"
    "gl.activeTexture(gl.TEXTURE0);hasNight=1;lastPaint='';requestDraw()}\n"
    "nightImg.onload=uploadNight;")

# 2. premultiplied context
sub("canvas.getContext('webgl',{alpha:true,antialias:true,premultipliedAlpha:false})",
    "canvas.getContext('webgl',{alpha:true,antialias:true,premultipliedAlpha:true})")

# 3. fragment shader
start = s.index("const fs=`")
end = s.index("`;", start) + 2
s = s[:start] + (
    "const fs=`precision highp float;uniform vec2 size,center;uniform float radius,hasNight;uniform vec3 east,north,front,sun;"
    "uniform sampler2D earth,night;void main(){vec2 xy=(gl_FragCoord.xy-center)/radius;float d=dot(xy,xy);"
    "if(d>1.0){float g=exp(-(sqrt(d)-1.)*16.)*.42;gl_FragColor=vec4(vec3(.20,.52,1.)*g,g);return;}"
    "float z=sqrt(max(0.,1.-d));vec3 n=xy.x*east+xy.y*north+z*front;float lon=atan(n.y,n.x);float lat=asin(clamp(n.z,-1.,1.));"
    "vec2 uv=vec2(fract(lon/6.28318530718+.5),.5-lat/3.14159265359);vec3 c=texture2D(earth,uv).rgb;"
    "float sea=clamp((c.b-max(c.r,c.g))*4.5+.12,0.,1.);vec3 land=c*vec3(.74,.88,1.0);vec3 ocean=c*vec3(.22,.50,1.05)+vec3(.004,.014,.045);"
    "c=mix(land,ocean,sea);float l=dot(n,sun);float day=smoothstep(-.10,.22,l);vec3 lit=c*(.62+.62*max(l,0.));"
    "vec3 lights=hasNight>.5?texture2D(night,uv).rgb*vec3(1.25,1.02,.70):vec3(0.);vec3 dark=c*.30+lights*.95;"
    "c=mix(dark,lit,day);c+=vec3(1.,.46,.20)*exp(-pow(l*7.,2.))*.07;float rim=pow(1.-z,3.4);"
    "c=mix(c,vec3(.30,.62,1.),rim*(.30+.38*day));float edge=smoothstep(1.,.994,sqrt(d));gl_FragColor=vec4(c*edge,edge);}`;"
) + s[end:]

# 4. uniforms and the night texture unit
sub("for(const n of ['size','center','radius','east','north','front','earth'])uniforms[n]=gl.getUniformLocation(program,n);",
    "for(const n of ['size','center','radius','east','north','front','earth','night','sun','hasNight'])uniforms[n]=gl.getUniformLocation(program,n);")
sub("gl.uniform1i(uniforms.earth,0);engine='WebGL';return true;",
    "gl.uniform1i(uniforms.earth,0);nightTex=gl.createTexture();gl.activeTexture(gl.TEXTURE1);gl.bindTexture(gl.TEXTURE_2D,nightTex);"
    "gl.texImage2D(gl.TEXTURE_2D,0,gl.RGBA,1,1,0,gl.RGBA,gl.UNSIGNED_BYTE,new Uint8Array([0,0,0,255]));"
    "for(const [k,v] of [[gl.TEXTURE_MIN_FILTER,gl.LINEAR],[gl.TEXTURE_MAG_FILTER,gl.LINEAR],[gl.TEXTURE_WRAP_S,gl.REPEAT],[gl.TEXTURE_WRAP_T,gl.CLAMP_TO_EDGE]])gl.texParameteri(gl.TEXTURE_2D,k,v);"
    "gl.activeTexture(gl.TEXTURE0);gl.uniform1i(uniforms.night,1);engine='WebGL';uploadNight();return true;")

# 5. paint: sun uniform; repaint when the minute changes
sub("let k=[W,H,lon,lat,mag].join('|');", "const minute=Math.floor(Date.now()/6e4);let k=[W,H,lon,lat,mag,minute,hasNight].join('|');")
sub("for(const s of ['east','north','front'])gl.uniform3fv(uniforms[s],b[s]);gl.drawArrays(",
    "for(const s of ['east','north','front'])gl.uniform3fv(uniforms[s],b[s]);const sp=subsolar(new Date());"
    "gl.uniform3fv(uniforms.sun,world(sp.lon,sp.lat));gl.uniform1f(uniforms.hasNight,hasNight);gl.drawArrays(")
sub("new ResizeObserver(()=>{lastPaint='';requestDraw()}).observe(wrap);",
    "new ResizeObserver(()=>{lastPaint='';requestDraw()}).observe(wrap);setInterval(()=>{if(isGlobe&&!document.hidden)requestDraw()},6e4);")
sub("if(isGlobe)$('basemapCredit').textContent='NASA Blue Marble · historical imagery · orthographic globe';",
    "if(isGlobe)$('basemapCredit').textContent='NASA Blue Marble + VIIRS Black Marble 2016 · historical imagery · sun position now (UTC)';")
sub("if(isGlobe){$('basemapCredit').textContent='NASA Blue Marble · historical imagery · orthographic globe';",
    "if(isGlobe){$('basemapCredit').textContent='NASA Blue Marble + VIIRS Black Marble 2016 · historical imagery · sun position now (UTC)';")
sub("<span class=\"globe-tag\">ORTHOGRAPHIC · HISTORICAL IMAGERY</span>",
    "<span class=\"globe-tag\">HISTORICAL IMAGERY · REAL SUN POSITION</span>")

p.write_text(s, encoding="utf-8", newline="")
print("patched", p)
