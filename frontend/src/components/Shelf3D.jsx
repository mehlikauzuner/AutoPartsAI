import { useEffect, useRef } from "react";
import * as THREE from "three";
import { OrbitControls } from "three/examples/jsm/controls/OrbitControls.js";

// Depo rafları için 3D görünüm (Three.js).
// - Raflar sıralar hâlinde dizilir; her rafın katları (alttan 1) ve gözleri (soldan 1) vardır.
// - Dolu gözlerde ürün kutusu, `highlight` edilen gözde yanıp sönen kırmızı kutu ve etiket olur.
// - `selectable` açıkken bir göze tıklamak onSelect({ rack_id, level, slot }) çağırır.

const SLOT_W = 0.5;   // göz genişliği (m)
const DEPTH = 0.45;   // raf derinliği
const LEVEL_H = 0.42; // kat yüksekliği
const POST = 0.035;   // dikme kalınlığı
const BOARD = 0.025;  // raf tahtası kalınlığı
const GAP = 0.7;      // yan yana raflar arası
const AISLE = 1.7;    // raf sıraları arası koridor
const PER_ROW = 5;

const BOX_COLORS = [0x3b6ea5, 0x4f8a5b, 0xb07a2a, 0x7a5aa5, 0x2f8f8f, 0x8a5a44, 0x5b6b7a];

function hash(text) {
  let h = 0;
  for (const ch of text || "") h = (h * 31 + ch.charCodeAt(0)) | 0;
  return Math.abs(h);
}

function makeLabel(text, { bg = "#ffffff", fg = "#181f28", size = 0.16, bold = true, onTop = false } = {}) {
  const canvas = document.createElement("canvas");
  const ctx = canvas.getContext("2d");
  const font = `${bold ? "600 " : ""}44px Inter, -apple-system, sans-serif`;
  ctx.font = font;
  const w = Math.ceil(ctx.measureText(text).width) + 40;
  canvas.width = w;
  canvas.height = 72;
  ctx.font = font;
  ctx.fillStyle = bg;
  ctx.beginPath();
  ctx.roundRect(0, 0, w, 72, 18);
  ctx.fill();
  ctx.fillStyle = fg;
  ctx.textBaseline = "middle";
  ctx.fillText(text, 20, 38);
  const texture = new THREE.CanvasTexture(canvas);
  texture.colorSpace = THREE.SRGBColorSpace;
  // Raf/kat etiketleri rafların arkasında kalınca gizlenir; vurgu etiketi (onTop) her zaman görünür.
  const sprite = new THREE.Sprite(new THREE.SpriteMaterial({ map: texture, depthTest: !onTop, transparent: true }));
  sprite.scale.set((size * w) / 72, size, 1);
  sprite.renderOrder = onTop ? 10 : 1;
  return sprite;
}

/** Rafın sahnedeki sol-ön-alt köşesi ve genişliği. */
function rackFrame(index, rack, racks) {
  const perRow = Math.min(PER_ROW, racks.length);
  const row = Math.floor(index / perRow);
  const col = index % perRow;
  const widths = racks.map((r) => r.slots * SLOT_W);
  const rowStart = row * perRow;
  let x = 0;
  for (let i = rowStart; i < rowStart + col; i++) x += widths[i] + GAP;
  return { x, z: -row * (DEPTH + AISLE), width: rack.slots * SLOT_W };
}

export function slotCenter(frame, level, slot) {
  return new THREE.Vector3(
    frame.x + (slot - 0.5) * SLOT_W,
    (level - 1) * LEVEL_H + BOARD + LEVEL_H * 0.32,
    frame.z - DEPTH / 2,
  );
}

const same = (a, b) => a && b && a.rack_id === b.rack_id && a.level === b.level && a.slot === b.slot;

export default function Shelf3D({ layout, items = [], highlight = null, selected = null, selectable = false, onSelect, height = 460 }) {
  const mountRef = useRef(null);
  const ctxRef = useRef(null);
  const onSelectRef = useRef(onSelect);
  onSelectRef.current = onSelect;
  const selectableRef = useRef(selectable);
  selectableRef.current = selectable;

  // Sahne, kamera ve döngü bir kez kurulur.
  useEffect(() => {
    const mount = mountRef.current;
    const renderer = new THREE.WebGLRenderer({ antialias: true });
    renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2));
    renderer.setClearColor(0xeef1f5);
    mount.appendChild(renderer.domElement);

    const scene = new THREE.Scene();
    scene.add(new THREE.HemisphereLight(0xffffff, 0xb8c0cc, 1.6));
    const sun = new THREE.DirectionalLight(0xffffff, 1.4);
    sun.position.set(4, 8, 6);
    scene.add(sun);

    const camera = new THREE.PerspectiveCamera(42, 1, 0.05, 200);
    const controls = new OrbitControls(camera, renderer.domElement);
    controls.enableDamping = true;
    controls.maxPolarAngle = Math.PI * 0.49;
    controls.minDistance = 0.8;
    controls.maxDistance = 40;

    const world = new THREE.Group();
    scene.add(world);
    const ctx = { renderer, scene, camera, controls, world, hits: [], pulse: [], hover: null, fly: null };
    ctxRef.current = ctx;

    const resize = () => {
      const w = mount.clientWidth || 600;
      const h = mount.clientHeight || height;
      renderer.setSize(w, h);
      camera.aspect = w / h;
      camera.updateProjectionMatrix();
    };
    resize();
    const ro = new ResizeObserver(resize);
    ro.observe(mount);

    // Tıklama ile göz seçimi (sürükleme ile döndürmeyi tıklama saymamak için mesafe kontrolü)
    const ray = new THREE.Raycaster();
    const pointer = new THREE.Vector2();
    let down = null;
    const pick = (event) => {
      const rect = renderer.domElement.getBoundingClientRect();
      pointer.set(((event.clientX - rect.left) / rect.width) * 2 - 1, -((event.clientY - rect.top) / rect.height) * 2 + 1);
      ray.setFromCamera(pointer, camera);
      return ray.intersectObjects(ctx.hits, false)[0]?.object || null;
    };
    const onDown = (e) => { down = { x: e.clientX, y: e.clientY }; };
    const onUp = (e) => {
      if (!down || Math.hypot(e.clientX - down.x, e.clientY - down.y) > 5) return;
      down = null;
      if (!selectableRef.current) return;
      const hit = pick(e);
      if (hit) onSelectRef.current?.({ ...hit.userData });
    };
    const onMove = (e) => {
      if (!selectableRef.current) return;
      const hit = pick(e);
      if (ctx.hover && ctx.hover !== hit) ctx.hover.material.opacity = 0;
      if (hit) hit.material.opacity = 0.28;
      ctx.hover = hit;
      renderer.domElement.style.cursor = hit ? "pointer" : "grab";
    };
    renderer.domElement.addEventListener("pointerdown", onDown);
    renderer.domElement.addEventListener("pointerup", onUp);
    renderer.domElement.addEventListener("pointermove", onMove);

    let raf;
    const clock = new THREE.Clock();
    const loop = () => {
      const t = clock.getElapsedTime();
      for (const m of ctx.pulse) {
        m.material.emissiveIntensity = 0.35 + 0.35 * (1 + Math.sin(t * 5)) / 2;
      }
      if (ctx.fly) {
        const { target, position } = ctx.fly;
        controls.target.lerp(target, 0.08);
        camera.position.lerp(position, 0.08);
        if (camera.position.distanceTo(position) < 0.01) ctx.fly = null;
      }
      controls.update();
      renderer.render(scene, camera);
      raf = requestAnimationFrame(loop);
    };
    loop();

    return () => {
      cancelAnimationFrame(raf);
      ro.disconnect();
      controls.dispose();
      renderer.domElement.removeEventListener("pointerdown", onDown);
      renderer.domElement.removeEventListener("pointerup", onUp);
      renderer.domElement.removeEventListener("pointermove", onMove);
      renderer.dispose();
      mount.removeChild(renderer.domElement);
      ctxRef.current = null;
    };
  }, [height]);

  // Raflar, ürünler ve vurgu değiştikçe dünyayı yeniden kur.
  useEffect(() => {
    const ctx = ctxRef.current;
    if (!ctx) return;
    const { world, camera, controls } = ctx;
    world.traverse((o) => {
      o.geometry?.dispose?.();
      if (o.material) (Array.isArray(o.material) ? o.material : [o.material]).forEach((m) => { m.map?.dispose(); m.dispose(); });
    });
    world.clear();
    ctx.hits = [];
    ctx.pulse = [];
    ctx.hover = null;

    const racks = layout?.racks || [];
    const metal = new THREE.MeshStandardMaterial({ color: 0x5a6570, metalness: 0.5, roughness: 0.5 });
    const board = new THREE.MeshStandardMaterial({ color: 0xc9a77a, roughness: 0.8 });
    const bounds = new THREE.Box3();
    const frames = {};

    racks.forEach((rack, i) => {
      const f = rackFrame(i, rack, racks);
      frames[rack.id] = f;
      const H = rack.levels * LEVEL_H + BOARD;
      // dikmeler
      for (const dx of [0, f.width]) {
        for (const dz of [0, -DEPTH]) {
          const post = new THREE.Mesh(new THREE.BoxGeometry(POST, H + 0.05, POST), metal);
          post.position.set(f.x + dx, (H + 0.05) / 2, f.z + dz);
          world.add(post);
        }
      }
      // kat tahtaları (en alt + her katın tavanı)
      for (let l = 0; l <= rack.levels; l++) {
        const b = new THREE.Mesh(new THREE.BoxGeometry(f.width + POST, BOARD, DEPTH + POST), board);
        b.position.set(f.x + f.width / 2, l * LEVEL_H + BOARD / 2, f.z - DEPTH / 2);
        world.add(b);
      }
      // raf adı
      const label = makeLabel(rack.name, { bg: "#181f28", fg: "#ffffff", size: 0.2 });
      label.position.set(f.x + f.width / 2, H + 0.22, f.z - DEPTH / 2);
      world.add(label);
      // kat numaraları (rafın solunda)
      for (let l = 1; l <= rack.levels; l++) {
        const kl = makeLabel(`K${l}`, { bg: "rgba(255,255,255,0.85)", fg: "#5f6368", size: 0.09, bold: false });
        kl.position.set(f.x - 0.12, (l - 1) * LEVEL_H + LEVEL_H / 2, f.z);
        world.add(kl);
      }
      // tıklanabilir gözler
      for (let l = 1; l <= rack.levels; l++) {
        for (let s = 1; s <= rack.slots; s++) {
          const hit = new THREE.Mesh(
            new THREE.BoxGeometry(SLOT_W * 0.94, LEVEL_H * 0.86, DEPTH * 0.94),
            new THREE.MeshBasicMaterial({ color: 0x1a73e8, transparent: true, opacity: 0, depthWrite: false }),
          );
          hit.position.set(f.x + (s - 0.5) * SLOT_W, (l - 1) * LEVEL_H + BOARD + LEVEL_H * 0.43, f.z - DEPTH / 2);
          hit.userData = { rack_id: rack.id, level: l, slot: s, rack_name: rack.name };
          world.add(hit);
          ctx.hits.push(hit);
        }
      }
      bounds.expandByPoint(new THREE.Vector3(f.x - 0.3, 0, f.z + 0.3));
      bounds.expandByPoint(new THREE.Vector3(f.x + f.width + 0.3, H + 0.4, f.z - DEPTH - 0.3));
    });

    // zemin
    const size = bounds.isEmpty() ? new THREE.Vector3(4, 1, 4) : bounds.getSize(new THREE.Vector3());
    const center = bounds.isEmpty() ? new THREE.Vector3() : bounds.getCenter(new THREE.Vector3());
    const floor = new THREE.Mesh(
      new THREE.PlaneGeometry(size.x + 6, Math.abs(size.z) + 6),
      new THREE.MeshStandardMaterial({ color: 0xdde2e8, roughness: 1 }),
    );
    floor.rotation.x = -Math.PI / 2;
    floor.position.set(center.x, 0, center.z);
    world.add(floor);

    // ürün kutuları (göz başına bir kutu; aynı gözde birden çok ürün varsa adet toplanır)
    const bySlot = new Map();
    for (const it of items) {
      if (!frames[it.rack_id] || it.qty <= 0) continue;
      const key = `${it.rack_id}|${it.level}|${it.slot}`;
      bySlot.set(key, [...(bySlot.get(key) || []), it]);
    }
    let focus = null;
    for (const [key, list] of bySlot) {
      const [rid, level, slot] = key.split("|").map(Number);
      const loc = { rack_id: rid, level, slot };
      const hot = same(loc, highlight);
      const f = frames[rid];
      const color = BOX_COLORS[hash(list[0].brand || list[0].oem || list[0].name) % BOX_COLORS.length];
      const mat = new THREE.MeshStandardMaterial({
        color: hot ? 0xd93025 : color, roughness: 0.6,
        emissive: hot ? 0xd93025 : 0x000000, emissiveIntensity: hot ? 0.5 : 0,
      });
      const box = new THREE.Mesh(new THREE.BoxGeometry(SLOT_W * 0.78, LEVEL_H * 0.6, DEPTH * 0.72), mat);
      box.position.copy(slotCenter(f, level, slot)).add(new THREE.Vector3(0, LEVEL_H * 0.02, 0));
      world.add(box);
      if (hot) {
        ctx.pulse.push(box);
        focus = box.position.clone();
      }
    }

    // vurgulanan göz boşsa (ör. yeni ürün yeri) yarı saydam kutu
    const ghost = (loc, color) => {
      const f = frames[loc.rack_id];
      if (!f) return null;
      const g = new THREE.Mesh(
        new THREE.BoxGeometry(SLOT_W * 0.84, LEVEL_H * 0.66, DEPTH * 0.8),
        new THREE.MeshStandardMaterial({ color, transparent: true, opacity: 0.45, emissive: color, emissiveIntensity: 0.4 }),
      );
      g.position.copy(slotCenter(f, loc.level, loc.slot));
      world.add(g);
      return g;
    };
    if (highlight && !focus) {
      const g = ghost(highlight, 0xd93025);
      if (g) { ctx.pulse.push(g); focus = g.position.clone(); }
    }
    if (selected && !same(selected, highlight)) ghost(selected, 0x1e8e3e);

    // vurgu etiketi
    if (highlight && focus) {
      const rack = racks.find((r) => r.id === highlight.rack_id);
      const text = highlight.label || `${rack?.name || "Raf"} · Kat ${highlight.level} · Göz ${highlight.slot}`;
      const tag = makeLabel(text, { bg: "#d93025", fg: "#ffffff", size: 0.13, onTop: true });
      tag.position.copy(focus).add(new THREE.Vector3(0, LEVEL_H * 0.75, 0.15));
      world.add(tag);
    }

    // kamera: vurgu varsa o göze yaklaş, yoksa tüm depoyu göster
    if (focus) {
      ctx.fly = { target: focus, position: focus.clone().add(new THREE.Vector3(0.9, 0.8, 3.0)) };
    } else if (ctx.placed !== racks.length) {
      // Tüm rafları ekrana sığdır: yatay ve dikey görüş açısına göre gereken uzaklık
      const vfov = (camera.fov * Math.PI) / 180;
      const hfov = 2 * Math.atan(Math.tan(vfov / 2) * camera.aspect);
      const dist = 1.08 * Math.max(
        (size.x / 2 + 0.4) / Math.tan(hfov / 2),
        (Math.max(size.y, Math.abs(size.z)) / 2 + 0.6) / Math.tan(vfov / 2),
        2.5,
      );
      controls.target.copy(center).setY(Math.min(size.y / 2, 0.9));
      camera.position.copy(controls.target).add(new THREE.Vector3(0.12, 0.5, 1).normalize().multiplyScalar(dist));
      ctx.placed = racks.length;
    }
    controls.update();
  }, [layout, items, highlight, selected]);

  return <div className="shelf3d" ref={mountRef} style={{ height }} />;
}
