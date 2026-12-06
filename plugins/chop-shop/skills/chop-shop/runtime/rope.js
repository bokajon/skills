/**
 * Rope (and the chain core the hose reuses): verlet points with distance constraints. Every hit frays it, the last hit tears it at the
 * hit point. The lower piece falls, the upper piece stays hanging on the anchor and leaves one trace object.
 */
import { groundClamp, nearestParticle } from './common.js';
export class Chain {
    n;
    pos;
    prev;
    invM;
    alive;
    segments;
    rest;
    constructor(segments, rest) {
        this.segments = segments;
        this.rest = rest;
        this.n = segments + 1;
        this.pos = new Float64Array(this.n * 3);
        this.prev = new Float64Array(this.n * 3);
        this.invM = new Float64Array(this.n).fill(1);
        this.alive = new Array(segments).fill(true);
    }
    /** Lays the chain out as a straight line from `from` to `to`. */
    layout(from, to) {
        for (let i = 0; i < this.n; i++) {
            const t = i / this.segments;
            for (let c = 0; c < 3; c++) {
                const v = from[c] + (to[c] - from[c]) * t;
                this.pos[i * 3 + c] = v;
                this.prev[i * 3 + c] = v;
            }
        }
        this.alive.fill(true);
    }
    /** One verlet step (`damp` keeps that share of the velocity, `windPush` scales the wind). */
    integrate(h, env, damp, windPush) {
        for (let i = 0; i < this.n; i++) {
            const k = i * 3;
            for (let c = 0; c < 3; c++) {
                const x = this.pos[k + c];
                const v = (x - this.prev[k + c]) * damp;
                this.prev[k + c] = x;
                const acc = (c === 1 ? -env.gravity : 0) + env.wind[c] * windPush;
                this.pos[k + c] = x + v + acc * h * h;
            }
        }
    }
    /** Distance constraints, mass weighted, only for segments still alive. */
    solve(iterations) {
        for (let it = 0; it < iterations; it++) {
            for (let s = 0; s < this.segments; s++) {
                if (!this.alive[s])
                    continue;
                const a = s * 3;
                const b = a + 3;
                const dx = this.pos[b] - this.pos[a];
                const dy = this.pos[b + 1] - this.pos[a + 1];
                const dz = this.pos[b + 2] - this.pos[a + 2];
                const len = Math.hypot(dx, dy, dz) || 1e-9;
                const w = this.invM[s] + this.invM[s + 1];
                if (w === 0)
                    continue;
                const f = (len - this.rest) / len / w;
                this.pos[a] += dx * f * this.invM[s];
                this.pos[a + 1] += dy * f * this.invM[s];
                this.pos[a + 2] += dz * f * this.invM[s];
                this.pos[b] -= dx * f * this.invM[s + 1];
                this.pos[b + 1] -= dy * f * this.invM[s + 1];
                this.pos[b + 2] -= dz * f * this.invM[s + 1];
            }
        }
    }
    pin(i, p) {
        for (let c = 0; c < 3; c++) {
            this.pos[i * 3 + c] = p[c];
            this.prev[i * 3 + c] = p[c];
        }
    }
    /** The segment whose middle is nearest to `p`. */
    nearestSegment(p) {
        let best = 0;
        let bestD = Infinity;
        for (let s = 0; s < this.segments; s++) {
            let d = 0;
            for (let c = 0; c < 3; c++) {
                const m = (this.pos[s * 3 + c] + this.pos[s * 3 + 3 + c]) / 2 - p[c];
                d += m * m;
            }
            if (d < bestD) {
                bestD = d;
                best = s;
            }
        }
        return best;
    }
    /** Largest relative stretch over the living segments (0 = every segment at rest length). */
    maxStretch() {
        let worst = 0;
        for (let s = 0; s < this.segments; s++) {
            if (!this.alive[s])
                continue;
            const len = Math.hypot(this.pos[s * 3 + 3] - this.pos[s * 3], this.pos[s * 3 + 4] - this.pos[s * 3 + 1], this.pos[s * 3 + 5] - this.pos[s * 3 + 2]);
            worst = Math.max(worst, Math.abs(len / this.rest - 1));
        }
        return worst;
    }
}
export class Rope {
    id = 'rope';
    label = 'Rope';
    durability;
    hits = 0;
    broken = false;
    anchor;
    /** Segments that took a hit (drawn as frayed tufts). */
    fray = [];
    /** Index of the segment that tore, -1 while whole. */
    tornAt = -1;
    chain;
    home;
    constructor(anchor, durability = 4, segments = 10, length = 3) {
        this.home = [...anchor];
        this.anchor = [...anchor];
        this.durability = durability;
        this.chain = new Chain(segments, length / segments);
        this.chain.invM[0] = 0;
        this.chain.invM[segments] = 0.2;
        this.reset();
    }
    get pos() {
        return this.chain.pos;
    }
    get prev() {
        return this.chain.prev;
    }
    reset() {
        this.hits = 0;
        this.broken = false;
        this.tornAt = -1;
        this.fray.length = 0;
        this.anchor = [...this.home];
        const a = this.anchor;
        this.chain.layout(a, [a[0], a[1] - this.chain.rest * this.chain.segments, a[2]]);
    }
    setAnchor(x, y) {
        this.anchor[0] = x;
        this.anchor[1] = Math.max(1.2, y);
    }
    step(dt, env, sink) {
        void sink;
        const sub = 2;
        const h = dt / sub;
        for (let s = 0; s < sub; s++) {
            this.chain.integrate(h, env, 0.995, 0.15);
            this.chain.pin(0, this.anchor);
            this.chain.solve(24);
            this.chain.pin(0, this.anchor);
            for (let i = 0; i < this.chain.n; i++)
                groundClamp(this.chain.pos, this.chain.prev, i, env.ground + 0.03);
        }
    }
    hit(p, cause, sink) {
        void cause;
        if (this.broken)
            return false;
        this.hits++;
        const seg = this.chain.nearestSegment(p);
        this.fray.push(seg);
        if (this.hits >= this.durability) {
            this.broken = true;
            this.tornAt = seg;
            this.chain.alive[seg] = false;
            sink.add({ part: 'rope', kind: 'ropeEnd', x: this.chain.pos[seg * 3], y: this.chain.pos[seg * 3 + 1], z: this.chain.pos[seg * 3 + 2], size: seg });
        }
        return true;
    }
    nearest(p) {
        return nearestParticle(this.chain.pos, p);
    }
    status() {
        return this.broken ? 'torn' : `frayed ${this.hits}/${this.durability}`;
    }
}
