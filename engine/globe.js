// Globe scene for template.html: a three.js earth that turns to each stop as it is spoken,
// lights the stop's country, pins a place and draws arcs between places.
// Every value is driven by the GSAP timeline `tl` and redrawn in a renderer after each seek,
// so a frame depends only on its time (the renderer captures frames out of order).
//
// scene: { type: "globe", label?, stops: [{ country?, lat?, lon?, zoom?, pin?, cue? }],
//          arcs?: [{ from, to, cue?, label? }] }
//   country  Natural Earth English name ("Thailand", "United Kingdom"; aliases below), lit in the accent colour
//   lat/lon  where to look (default: the country's middle); zoom 1 = whole globe, 2-4 = closer
//   pin      a label pinned at lat/lon (or the country's middle)
//   arcs     from/to: a country name or [lat, lon]; the arc draws itself on its cue

const GLOBE_ALIASES = {
  "England": "United Kingdom", "Scotland": "United Kingdom", "Wales": "United Kingdom", "UK": "United Kingdom",
  "USA": "United States of America", "United States": "United States of America", "US": "United States of America",
  "Korea": "South Korea", "Czech Republic": "Czechia", "Holland": "Netherlands", "Ivory Coast": "Côte d'Ivoire",
  "DR Congo": "Dem. Rep. Congo", "Bosnia": "Bosnia and Herz.",
  "ไทย": "Thailand", "ประเทศไทย": "Thailand", "อังกฤษ": "United Kingdom", "สเปน": "Spain", "ฝรั่งเศส": "France",
  "เยอรมนี": "Germany", "อิตาลี": "Italy", "โปรตุเกส": "Portugal", "บราซิล": "Brazil", "อาร์เจนตินา": "Argentina",
  "ญี่ปุ่น": "Japan", "เกาหลีใต้": "South Korea", "จีน": "China", "อเมริกา": "United States of America",
  "เวียดนาม": "Vietnam", "ซาอุดีอาระเบีย": "Saudi Arabia", "เนเธอร์แลนด์": "Netherlands",
};

let GLOBE_WORLD = null;   // { features: Map name -> GeoJSON feature, borders, coasts } parsed once per page
function globeWorld() {
  if (GLOBE_WORLD) return GLOBE_WORLD;
  const topo = window.WORLD_50M, obj = topo.objects.countries;
  const features = new Map();
  for (const f of topojson.feature(topo, obj).features) features.set(f.properties.name, f);
  GLOBE_WORLD = {
    features,
    borders: topojson.mesh(topo, obj, (a, b) => a !== b).coordinates,
    coasts: topojson.mesh(topo, obj, (a, b) => a === b).coordinates,
  };
  return GLOBE_WORLD;
}
function globeFeature(name) {
  if (!name) return null;
  const w = globeWorld();
  const f = w.features.get(GLOBE_ALIASES[name] || name);
  if (!f) console.error(`globe: unknown country "${name}" (use the Natural Earth English name)`);
  return f || null;
}
// the middle of a country: the vertex average of its largest ring, longitudes unwrapped
function globeCentre(f) {
  const polys = f.geometry.type === "Polygon" ? [f.geometry.coordinates] : f.geometry.coordinates;
  let ring = polys[0][0];
  for (const p of polys) if (p[0].length > ring.length) ring = p[0];
  let sx = 0, sy = 0, prev = ring[0][0], off = 0;
  for (const [lon, lat] of ring) {
    if (lon - prev > 180) off -= 360; else if (prev - lon > 180) off += 360;
    prev = lon; sx += lon + off; sy += lat;
  }
  let lon = sx / ring.length;
  lon = ((lon + 540) % 360) - 180;
  return [sy / ring.length, lon];
}
function globePlace(p) {
  if (Array.isArray(p)) return p;
  if (p && typeof p === "object" && p.lat != null) return [p.lat, p.lon];
  const f = globeFeature(p);
  return f ? globeCentre(f) : [0, 0];
}

// point on the unit sphere, matching THREE.SphereGeometry's texture mapping (u = 0 at lon -180)
function globeVec(lat, lon, r = 1) {
  const la = lat * Math.PI / 180, ph = (lon + 180) * Math.PI / 180;
  return new THREE.Vector3(-Math.cos(ph) * Math.cos(la) * r, Math.sin(la) * r, Math.sin(ph) * Math.cos(la) * r);
}

// Draw polygons on an equirectangular canvas; rings are unwrapped and drawn three times so
// shapes crossing the date line close properly.
function globePaint(ctx, W, H, geoms, style) {
  const X = lon => (lon + 180) / 360 * W, Y = lat => (90 - lat) / 180 * H;
  for (const shift of [-W, 0, W]) {
    ctx.beginPath();
    for (const g of geoms) {
      const polys = g.type === "Polygon" ? [g.coordinates] : g.coordinates;
      for (const poly of polys) for (const ring of poly) {
        let prev = ring[0][0], off = 0;
        ring.forEach(([lon, lat], k) => {
          if (lon - prev > 180) off -= 360; else if (prev - lon > 180) off += 360;
          prev = lon;
          const x = X(lon + off) + shift, y = Y(lat);
          k ? ctx.lineTo(x, y) : ctx.moveTo(x, y);
        });
        ctx.closePath();
      }
    }
    if (style.fill) { ctx.fillStyle = style.fill; ctx.fill("evenodd"); }
    if (style.stroke) { ctx.strokeStyle = style.stroke; ctx.lineWidth = style.width || 2; ctx.stroke(); }
  }
}

// line strings on the sphere as one LineSegments; segments that jump the date line are skipped
function globeLines(lines, r, color, opacity) {
  const pos = [];
  for (const ls of lines) for (let k = 1; k < ls.length; k++) {
    const [a, b] = [ls[k - 1], ls[k]];
    if (Math.abs(a[0] - b[0]) > 180) continue;
    const va = globeVec(a[1], a[0], r), vb = globeVec(b[1], b[0], r);
    pos.push(va.x, va.y, va.z, vb.x, vb.y, vb.z);
  }
  const g = new THREE.BufferGeometry();
  g.setAttribute("position", new THREE.Float32BufferAttribute(pos, 3));
  return new THREE.LineSegments(g, new THREE.LineBasicMaterial({ color, transparent: true, opacity }));
}

const GLOBE_LAND_TEX = {};   // shared land texture per colour set
function globeLandTexture(colors) {
  const key = colors.join("|");
  if (GLOBE_LAND_TEX[key]) return GLOBE_LAND_TEX[key];
  const W = 4096, H = 2048, c = document.createElement("canvas");
  c.width = W; c.height = H;
  const ctx = c.getContext("2d");
  const sea = ctx.createLinearGradient(0, 0, 0, H);
  sea.addColorStop(0, colors[0]); sea.addColorStop(0.5, colors[1]); sea.addColorStop(1, colors[0]);
  ctx.fillStyle = sea; ctx.fillRect(0, 0, W, H);
  // graticule every 15 degrees
  ctx.strokeStyle = "rgba(255,255,255,0.05)"; ctx.lineWidth = 2;
  for (let lon = -180; lon <= 180; lon += 15) { const x = (lon + 180) / 360 * W; ctx.beginPath(); ctx.moveTo(x, 0); ctx.lineTo(x, H); ctx.stroke(); }
  for (let lat = -75; lat <= 75; lat += 15) { const y = (90 - lat) / 180 * H; ctx.beginPath(); ctx.moveTo(0, y); ctx.lineTo(W, y); ctx.stroke(); }
  globePaint(ctx, W, H, [...globeWorld().features.values()].map(f => f.geometry), { fill: colors[2] });
  const tex = new THREE.CanvasTexture(c);
  tex.colorSpace = THREE.SRGBColorSpace;
  tex.anisotropy = 8;
  return (GLOBE_LAND_TEX[key] = tex);
}

function globeScene(scene, line, s) {
  const css = getComputedStyle(document.documentElement);
  const v = n => css.getPropertyValue(n).trim();
  const ACCENT = v("--accent") || "#ffd23f", TEXT = v("--text") || "#f3f4f6", BG = v("--bg") || "#0c0e11";
  const world = globeWorld();
  const dur = line.end - line.start;
  const K = (window.PROFILE?.format?.height || 1920) / 1920;

  // the canvas fills the frame; the globe's centre sits low (VIEW_Y) so the caption reads above it
  const VIEW_Y = s.centerY || 1230, FULL_H = 2 * VIEW_Y;
  const canvas = document.createElement("canvas");
  Object.assign(canvas.style, { position: "absolute", left: 0, top: 0, width: DW + "px", height: "1920px" });
  scene.appendChild(canvas);
  const renderer = new THREE.WebGLRenderer({ canvas, antialias: true, alpha: true, preserveDrawingBuffer: true });
  renderer.setPixelRatio(K);
  renderer.setSize(DW, 1920, false);
  const FOV = 30;
  const camera = new THREE.PerspectiveCamera(FOV, DW / FULL_H, 0.01, 100);
  camera.setViewOffset(DW, FULL_H, 0, 0, DW, 1920);
  const three = new THREE.Scene();

  // tilt (latitude) outside, spin (longitude) inside: rotation.x = lat, rotation.y = -90 - lon faces lat/lon
  const tilt = new THREE.Group(), spin = new THREE.Group();
  tilt.add(spin); three.add(tilt);
  const earth = new THREE.Mesh(new THREE.SphereGeometry(1, 128, 96),
    new THREE.MeshBasicMaterial({ map: globeLandTexture(["#0a0d12", "#111722", "#263040"]) }));
  spin.add(earth);
  spin.add(globeLines(world.coasts, 1.0008, new THREE.Color("#5b6678"), 0.9));
  spin.add(globeLines(world.borders, 1.0008, new THREE.Color("#3c4656"), 0.8));

  // rim glow: a slightly larger back-facing shell, bright at the edge
  const glow = new THREE.Mesh(new THREE.SphereGeometry(1.12, 64, 48), new THREE.ShaderMaterial({
    side: THREE.BackSide, transparent: true, depthWrite: false, blending: THREE.AdditiveBlending,
    uniforms: { c: { value: new THREE.Color("#6fa8ff") } },
    vertexShader: "varying vec3 n; void main(){ n = normalize(normalMatrix * normal); gl_Position = projectionMatrix * modelViewMatrix * vec4(position,1.0); }",
    fragmentShader: "uniform vec3 c; varying vec3 n; void main(){ float i = pow(clamp(-n.z / 0.45, 0.0, 1.0), 2.0) * 0.85; gl_FragColor = vec4(c, i); }",
  }));
  three.add(glow);
  // soft shading so the globe reads as a ball: a front shell darkening towards the limb
  const shade = new THREE.Mesh(new THREE.SphereGeometry(1.002, 96, 64), new THREE.ShaderMaterial({
    transparent: true, depthWrite: false,
    vertexShader: "varying vec3 n; void main(){ n = normalize(normalMatrix * normal); gl_Position = projectionMatrix * modelViewMatrix * vec4(position,1.0); }",
    fragmentShader: "varying vec3 n; void main(){ float d = clamp(dot(n, normalize(vec3(-0.35,0.45,1.0))), 0.0, 1.0); gl_FragColor = vec4(0.0,0.0,0.0, 0.62 * (1.0 - d)); }",
  }));
  three.add(shade);

  // camera state, tweened on the timeline
  const stops = (s.stops || []).map(st => {
    const f = globeFeature(st.country);
    const [lat, lon] = st.lat != null ? [st.lat, st.lon] : f ? globeCentre(f) : [15, 100];
    return { ...st, f, lat, lon, t: st.cue ? cue(line, st.cue) : line.start + 0.3 };
  });
  const DIST = z => 1 + 8.4 / Math.max(0.6, z || 1);
  const first = stops[0] || { lat: 15, lon: 100, zoom: 1 };
  const cam = { lat: first.lat * 0.4, lon: first.lon + 70, d: DIST(0.85) };
  tl.set(cam, { lat: cam.lat, lon: cam.lon, d: cam.d }, line.start);
  let lonPrev = first.lon + 70;
  stops.forEach((st, k) => {
    // travel the short way round
    let lon = st.lon;
    while (lon - lonPrev > 180) lon -= 360;
    while (lonPrev - lon > 180) lon += 360;
    const travel = k === 0 ? 1.1 : 1.3;
    const at = Math.max(line.start, st.t - 0.35);
    tl.to(cam, { lat: st.lat * 0.85, lon, d: DIST(st.zoom), duration: travel, ease: "power3.inOut" }, at);
    sfx("whoosh", at + 0.1, 0.5);
    st.arrive = at + travel;
    lonPrev = lon;
  });
  // keep drifting after the last stop so no frame is frozen
  const last = stops.length ? stops[stops.length - 1].arrive : line.start;
  if (line.end > last) tl.to(cam, { lon: `-=${Math.min(10, (line.end - last) * 1.6)}`, duration: line.end - last, ease: "none" }, last);

  // lit countries: an accent fill painted on its own texture, faded in on arrival
  stops.filter(st => st.f).forEach(st => {
    const W = 2048, H = 1024, c = document.createElement("canvas");
    c.width = W; c.height = H;
    globePaint(c.getContext("2d"), W, H, [st.f.geometry], { fill: ACCENT });
    const map = new THREE.CanvasTexture(c);
    map.colorSpace = THREE.SRGBColorSpace;
    const mat = new THREE.MeshBasicMaterial({ map, transparent: true, opacity: 0, depthWrite: false });
    const shell = new THREE.Mesh(new THREE.SphereGeometry(1.0012, 128, 96), mat);
    spin.add(shell);
    const edge = globeLines((st.f.geometry.type === "Polygon" ? [st.f.geometry.coordinates] : st.f.geometry.coordinates).flat(),
      1.0016, new THREE.Color(ACCENT), 0);
    spin.add(edge);
    const t = st.arrive - 0.35;
    tl.to(mat, { opacity: 0.7, duration: 0.5, ease: "power2.out" }, t);
    tl.to(edge.material, { opacity: 1, duration: 0.5, ease: "power2.out" }, t);
    sfx("pop", t, 0.5);
  });

  // pins: a DOM dot + label (crisp Thai text) placed where the 3D point projects
  const pins = stops.filter(st => st.pin).map(st => {
    const p = st.pinAt ? globePlace(st.pinAt) : [st.lat, st.lon];
    const node = el("div", "gpin", `<i></i><b>${st.pin}</b>`);
    scene.appendChild(node);
    const o = { a: 0 };
    tl.fromTo(o, { a: 0 }, { a: 1, duration: 12 * F, ease: "back.out(2.2)" }, st.arrive - 0.15);
    sfx("pop", st.arrive - 0.1, 0.7);
    return { node, vec: globeVec(p[0], p[1], 1.002), o };
  });

  // arcs: a raised great-circle tube that grows from one place to the other, a dot rides its head
  const arcs = (s.arcs || []).map(a => {
    const A = globePlace(a.from), B = globePlace(a.to);
    const va = globeVec(A[0], A[1]), vb = globeVec(B[0], B[1]);
    const ang = va.angleTo(vb), lift = 0.06 + ang * 0.22, N = 96, pts = [];
    for (let k = 0; k <= N; k++) {
      const u = k / N, q = new THREE.Vector3().copy(va).lerp(vb, u).normalize();
      // slerp-ish: renormalised lerp, lifted in the middle
      pts.push(q.multiplyScalar(1.002 + Math.sin(Math.PI * u) * lift));
    }
    const curve = new THREE.CatmullRomCurve3(pts);
    const geo = new THREE.TubeGeometry(curve, N, 0.0065, 8, false);
    const tube = new THREE.Mesh(geo, new THREE.MeshBasicMaterial({ color: new THREE.Color(ACCENT) }));
    geo.setDrawRange(0, 0);
    spin.add(tube);
    const head = new THREE.Mesh(new THREE.SphereGeometry(0.016, 16, 12), new THREE.MeshBasicMaterial({ color: new THREE.Color(TEXT) }));
    head.visible = false;
    spin.add(head);
    const t = a.cue ? cue(line, a.cue) : (stops.length ? stops[stops.length - 1].arrive : line.start + 0.6);
    const o = { p: 0 };
    tl.fromTo(o, { p: 0 }, { p: 1, duration: 1.1, ease: "power2.inOut" }, t);
    sfx("whoosh", t, 0.4);
    let label = null;
    if (a.label) {
      label = el("div", "gpin garc", `<b>${a.label}</b>`);
      scene.appendChild(label);
    }
    return { o, geo, head, curve, total: geo.index.count, label, mid: pts[N >> 1] };
  });

  // the globe rises in and settles
  const intro = { s: 0.82, a: 0 };
  tl.fromTo(intro, { s: 0.82, a: 0 }, { s: 1, a: 1, duration: 18 * F, ease: "expo.out" }, line.start);

  if (s.label) typeLabel(scene, s.label, s.labelTop || 300, line.start + 6 * F);
  if (line.caption) caption(scene, line, s.captionTop || 380);

  const proj = new THREE.Vector3(), world_ = new THREE.Vector3(), camDir = new THREE.Vector3();
  renderers.push(() => {
    const t = tl.time();
    if (t < line.start - 0.1 || t > line.end + 0.3) return;
    tilt.rotation.x = cam.lat * Math.PI / 180;
    spin.rotation.y = (-90 - cam.lon) * Math.PI / 180;
    tilt.scale.setScalar(intro.s);
    glow.scale.setScalar(intro.s);
    shade.scale.setScalar(intro.s);
    canvas.style.opacity = intro.a;
    camera.position.set(0, 0, cam.d);
    camera.lookAt(0, 0, 0);
    camera.updateMatrixWorld();
    three.updateMatrixWorld();
    for (const a of arcs) {
      const n = Math.floor(a.o.p * a.total / 48) * 48;   // whole rings of the tube
      a.geo.setDrawRange(0, n);
      a.head.visible = a.o.p > 0.01 && a.o.p < 0.995;
      if (a.head.visible) a.head.position.copy(a.curve.getPoint(a.o.p));
      if (a.label) place(a.label, a.mid, a.o.p > 0.6 ? Math.min(1, (a.o.p - 0.6) * 4) : 0, -40);
    }
    for (const p of pins) place(p.node, p.vec, p.o.a, 0);
    renderer.render(three, camera);
  });
  // a DOM node over a point on the globe; hidden behind the limb
  function place(node, vec, a, dy) {
    world_.copy(vec).applyMatrix4(spin.matrixWorld);
    camDir.copy(camera.position).sub(world_).normalize();
    const facing = world_.clone().normalize().dot(camDir);
    proj.copy(world_).project(camera);
    const x = (proj.x + 1) / 2 * DW, y = (1 - proj.y) / 2 * 1920 + dy;
    node.style.transform = `translate(${x}px, ${y}px) scale(${0.6 + 0.4 * a})`;
    node.style.opacity = facing > 0.12 ? a * Math.min(1, (facing - 0.12) * 6) : 0;
  }
}
