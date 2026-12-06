/**
 * Canopy (umbrella cloth): a triangle mesh of one hub, three free rings and a rim pinned to eight ribs. Edge springs hold the cloth together, a soft
 * pull to the dome shape lets it billow in wind and lag behind the host. A hit removes triangles around the hit point (more with every hit), so the
 * hole grows and the lift, proportional to the intact area, goes down. Each torn piece leaves one rag on the ground.
 */
import { nearestParticle } from './common.js';
const RINGS = 4;
const SPOKES = 8;
const RIM = 1.2;
const DROP = 0.35;
const POLE = 0.9;
const vert = (ring, spoke) => (ring === 0 ? 0 : 1 + (ring - 1) * SPOKES + (spoke % SPOKES));
export class Canopy {
    id = 'canopy';
    label = 'Canopy';
    durability;
    hits = 0;
    broken = false;
    anchor;
    pos;
    prev;
    tris = [];
    /** Free-floating pieces: removed triangles falling away (for drawing). */
    fragments = [];
    nv = 1 + (RINGS) * SPOKES;
    local;
    edges = [];
    home;
    constructor(anchor, durability = 4) {
        this.home = [...anchor];
        this.anchor = [...anchor];
        this.durability = durability;
        this.pos = new Float64Array(this.nv * 3);
        this.prev = new Float64Array(this.nv * 3);
        this.local = new Float64Array(this.nv * 3);
        for (let r = 1; r <= RINGS; r++) {
            for (let k = 0; k < SPOKES; k++) {
                const i = vert(r, k) * 3;
                const a = (2 * Math.PI * k) / SPOKES;
                const t = r / RINGS;
                this.local[i] = Math.cos(a) * RIM * t;
                this.local[i + 1] = -DROP * t * t;
                this.local[i + 2] = Math.sin(a) * RIM * t;
            }
        }
        const add = (a, b, c) => {
            this.tris.push({ v: [a, b, c], area: this.areaOf(a, b, c, this.local), alive: true });
        };
        for (let k = 0; k < SPOKES; k++)
            add(0, vert(1, k), vert(1, k + 1));
        for (let r = 1; r < RINGS; r++) {
            for (let k = 0; k < SPOKES; k++) {
                add(vert(r, k), vert(r, k + 1), vert(r + 1, k + 1));
                add(vert(r, k), vert(r + 1, k + 1), vert(r + 1, k));
            }
        }
        const seen = new Set();
        for (const t of this.tris) {
            for (const [a, b] of [[t.v[0], t.v[1]], [t.v[1], t.v[2]], [t.v[2], t.v[0]]]) {
                const key = a < b ? `${a}-${b}` : `${b}-${a}`;
                if (seen.has(key))
                    continue;
                seen.add(key);
                this.edges.push({ a, b, rest: Math.hypot(this.local[a * 3] - this.local[b * 3], this.local[a * 3 + 1] - this.local[b * 3 + 1], this.local[a * 3 + 2] - this.local[b * 3 + 2]) });
            }
        }
        this.reset();
    }
    areaOf(a, b, c, p) {
        const ux = p[b * 3] - p[a * 3];
        const uy = p[b * 3 + 1] - p[a * 3 + 1];
        const uz = p[b * 3 + 2] - p[a * 3 + 2];
        const vx = p[c * 3] - p[a * 3];
        const vy = p[c * 3 + 1] - p[a * 3 + 1];
        const vz = p[c * 3 + 2] - p[a * 3 + 2];
        return 0.5 * Math.hypot(uy * vz - uz * vy, uz * vx - ux * vz, ux * vy - uy * vx);
    }
    get hub() {
        return [this.anchor[0], this.anchor[1] + POLE, this.anchor[2]];
    }
    /** Where rib tip `k` is (the rim is pinned there). */
    ribTip(k) {
        const h = this.hub;
        const i = vert(RINGS, k) * 3;
        return [h[0] + this.local[i], h[1] + this.local[i + 1], h[2] + this.local[i + 2]];
    }
    get totalArea() {
        return this.tris.reduce((s, t) => s + t.area, 0);
    }
    get intactArea() {
        return this.tris.reduce((s, t) => s + (t.alive ? t.area : 0), 0);
    }
    get holeArea() {
        return this.totalArea - this.intactArea;
    }
    /** Lift as a share of the full canopy's lift: proportional to the intact area. */
    get lift() {
        return this.intactArea / this.totalArea;
    }
    reset() {
        this.hits = 0;
        this.broken = false;
        this.anchor = [...this.home];
        this.fragments.length = 0;
        for (const t of this.tris)
            t.alive = true;
        this.placeAtRest();
    }
    placeAtRest() {
        const h = this.hub;
        for (let i = 0; i < this.nv; i++) {
            for (let c = 0; c < 3; c++) {
                const v = h[c] + this.local[i * 3 + c];
                this.pos[i * 3 + c] = v;
                this.prev[i * 3 + c] = v;
            }
        }
    }
    setAnchor(x, y) {
        this.anchor[0] = x;
        this.anchor[1] = Math.max(0.8, y);
    }
    step(dt, env, sink) {
        void sink;
        const sub = 2;
        const h = dt / sub;
        const hub = this.hub;
        // How much cloth each vertex still carries (wind and shape pull act on that).
        const carry = new Float64Array(this.nv);
        const users = new Map();
        for (const t of this.tris) {
            if (!t.alive)
                continue;
            for (const v of t.v)
                carry[v] += 1;
        }
        for (const e of this.edges)
            users.set((e.a < e.b ? e.a : e.b) * 1000 + (e.a < e.b ? e.b : e.a), 0);
        for (const t of this.tris) {
            if (!t.alive)
                continue;
            for (const [a, b] of [[t.v[0], t.v[1]], [t.v[1], t.v[2]], [t.v[2], t.v[0]]]) {
                const key = (a < b ? a : b) * 1000 + (a < b ? b : a);
                users.set(key, (users.get(key) ?? 0) + 1);
            }
        }
        for (let s = 0; s < sub; s++) {
            for (let i = 1; i < this.nv - SPOKES; i++) {
                if (carry[i] === 0)
                    continue;
                for (let c = 0; c < 3; c++) {
                    const k = i * 3 + c;
                    const x = this.pos[k];
                    const v = (x - this.prev[k]) * 0.96;
                    this.prev[k] = x;
                    const rest = hub[c] + this.local[k];
                    const accel = (c === 1 ? -env.gravity * 0.6 : 0) + env.wind[c] * 1.4;
                    this.pos[k] = x + v + accel * h * h + (rest - x) * 0.07;
                }
            }
            for (let it = 0; it < 5; it++) {
                for (const e of this.edges) {
                    if (!users.get((e.a < e.b ? e.a : e.b) * 1000 + (e.a < e.b ? e.b : e.a)))
                        continue;
                    const a = e.a * 3;
                    const b = e.b * 3;
                    const dx = this.pos[b] - this.pos[a];
                    const dy = this.pos[b + 1] - this.pos[a + 1];
                    const dz = this.pos[b + 2] - this.pos[a + 2];
                    const len = Math.hypot(dx, dy, dz) || 1e-9;
                    const f = ((len - e.rest) / len) * 0.5;
                    const pa = e.a === 0 || e.a >= this.nv - SPOKES ? 0 : 1;
                    const pb = e.b === 0 || e.b >= this.nv - SPOKES ? 0 : 1;
                    const w = pa + pb;
                    if (w === 0)
                        continue;
                    this.pos[a] += ((dx * f * 2 * pa) / w);
                    this.pos[a + 1] += ((dy * f * 2 * pa) / w);
                    this.pos[a + 2] += ((dz * f * 2 * pa) / w);
                    this.pos[b] -= ((dx * f * 2 * pb) / w);
                    this.pos[b + 1] -= ((dy * f * 2 * pb) / w);
                    this.pos[b + 2] -= ((dz * f * 2 * pb) / w);
                }
            }
            // Hub and rim are fixed to the frame.
            this.setPinned(hub);
        }
        for (const f of this.fragments) {
            if (f.landed)
                continue;
            f.vy -= env.gravity * dt;
            f.y += f.vy * dt;
            if (f.y <= 0.02) {
                f.y = 0.02;
                f.landed = true;
            }
        }
    }
    setPinned(hub) {
        for (let c = 0; c < 3; c++) {
            this.pos[c] = hub[c];
            this.prev[c] = hub[c];
        }
        for (let i = this.nv - SPOKES; i < this.nv; i++) {
            for (let c = 0; c < 3; c++) {
                const v = hub[c] + this.local[i * 3 + c];
                this.pos[i * 3 + c] = v;
                this.prev[i * 3 + c] = v;
            }
        }
    }
    hit(p, cause, sink) {
        void cause;
        if (this.broken)
            return false;
        this.hits++;
        // Remove the `hits * 3` intact triangles nearest to the hit: the hole grows with every hit.
        const want = this.hits * 3;
        const ranked = this.tris
            .map((t, i) => {
            const cx = (this.pos[t.v[0] * 3] + this.pos[t.v[1] * 3] + this.pos[t.v[2] * 3]) / 3 - p[0];
            const cy = (this.pos[t.v[0] * 3 + 1] + this.pos[t.v[1] * 3 + 1] + this.pos[t.v[2] * 3 + 1]) / 3 - p[1];
            const cz = (this.pos[t.v[0] * 3 + 2] + this.pos[t.v[1] * 3 + 2] + this.pos[t.v[2] * 3 + 2]) / 3 - p[2];
            return { i, d: cx * cx + cy * cy + cz * cz };
        })
            .filter((r) => this.tris[r.i].alive)
            .sort((a, b) => a.d - b.d);
        let removed = 0;
        let cx = 0;
        let cz = 0;
        for (const r of ranked.slice(0, want)) {
            const t = this.tris[r.i];
            t.alive = false;
            removed += t.area;
            cx += (this.pos[t.v[0] * 3] + this.pos[t.v[1] * 3] + this.pos[t.v[2] * 3]) / 3;
            cz += (this.pos[t.v[0] * 3 + 2] + this.pos[t.v[1] * 3 + 2] + this.pos[t.v[2] * 3 + 2]) / 3;
            this.fragments.push({ tri: t.v, x: p[0], y: p[1], z: p[2], vy: 0, landed: false });
        }
        const n = Math.max(1, Math.min(want, ranked.length));
        sink.add({ part: 'canopy', kind: 'rag', x: cx / n, y: 0, z: cz / n, size: removed });
        if (this.hits >= this.durability)
            this.broken = true;
        return true;
    }
    nearest(p) {
        return nearestParticle(this.pos, p);
    }
    status() {
        return `lift ${Math.round(this.lift * 100)} %`;
    }
}
