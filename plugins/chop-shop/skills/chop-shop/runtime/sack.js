/**
 * Sack: a 3x3x3 lattice of particles held together by shape matching (Mueller 2005; rotation by the iterative quaternion method of Mueller 2016), so
 * it wobbles and swings live. Hanging from a short strap on the anchor. `fill` goes down by one step per hit, the rest shape shrinks with it and
 * the water that left freezes into one ice patch trace on the ground.
 */
import { Drops, groundClamp, nearestParticle } from './common.js';
const CELL = 0.3;
const STRAP = 0.45;
const idx = (i, j, k) => i + 3 * (j + 3 * k);
function buildHull() {
    const tris = [];
    const rest = (n) => [((n % 3) - 1) * CELL, (Math.floor(n / 3) % 3 - 1) * CELL, (Math.floor(n / 9) - 1) * CELL];
    for (let axis = 0; axis < 3; axis++) {
        for (const side of [0, 2]) {
            for (let u = 0; u < 2; u++) {
                for (let v = 0; v < 2; v++) {
                    const at = (du, dv) => {
                        const c = [0, 0, 0];
                        c[axis] = side;
                        c[(axis + 1) % 3] = u + du;
                        c[(axis + 2) % 3] = v + dv;
                        return idx(c[0], c[1], c[2]);
                    };
                    for (const t of [
                        [at(0, 0), at(1, 0), at(1, 1)],
                        [at(0, 0), at(1, 1), at(0, 1)],
                    ]) {
                        const [a, b, c] = [rest(t[0]), rest(t[1]), rest(t[2])];
                        const det = a[0] * (b[1] * c[2] - b[2] * c[1]) - a[1] * (b[0] * c[2] - b[2] * c[0]) + a[2] * (b[0] * c[1] - b[1] * c[0]);
                        tris.push({ a: t[0], b: t[1], c: t[2], flip: det < 0 });
                    }
                }
            }
        }
    }
    return tris;
}
const HULL = buildHull();
export class Sack {
    id = 'sack';
    label = 'Sack';
    durability;
    hits = 0;
    broken = false;
    anchor;
    fill = 1;
    pos = new Float64Array(27 * 3);
    prev = new Float64Array(27 * 3);
    drops = new Drops(120);
    ice = null;
    /** Current rest scale of the shape (follows `fill`). */
    scale = 1;
    q = new Float64Array(27 * 3);
    quat = [0, 0, 0, 1];
    home;
    constructor(anchor, durability = 4) {
        this.home = [...anchor];
        this.anchor = [...anchor];
        this.durability = durability;
        for (let n = 0; n < 27; n++) {
            this.q[n * 3] = ((n % 3) - 1) * CELL;
            this.q[n * 3 + 1] = (Math.floor(n / 3) % 3 - 1) * CELL;
            this.q[n * 3 + 2] = (Math.floor(n / 9) - 1) * CELL;
        }
        this.reset();
    }
    /** Rest scale for a fill level: an empty sack still has some cloth. */
    static scaleFor(fill) {
        return 0.3 + 0.7 * Math.cbrt(Math.max(0, fill));
    }
    reset() {
        this.hits = 0;
        this.broken = false;
        this.fill = 1;
        this.scale = 1;
        this.ice = null;
        this.drops.clear();
        this.quat.splice(0, 4, 0, 0, 0, 1);
        this.anchor = [...this.home];
        const cy = this.anchor[1] - STRAP - CELL;
        for (let n = 0; n < 27; n++) {
            this.pos[n * 3] = this.anchor[0] + this.q[n * 3];
            this.pos[n * 3 + 1] = cy + this.q[n * 3 + 1];
            this.pos[n * 3 + 2] = this.anchor[2] + this.q[n * 3 + 2];
            for (let c = 0; c < 3; c++)
                this.prev[n * 3 + c] = this.pos[n * 3 + c];
        }
    }
    setAnchor(x, y) {
        this.anchor[0] = x;
        this.anchor[1] = Math.max(1.6, y);
    }
    /** Volume of the lattice hull (boundary triangles against the centre, divergence theorem). */
    volume() {
        let cx = 0;
        let cy = 0;
        let cz = 0;
        for (let n = 0; n < 27; n++) {
            cx += this.pos[n * 3];
            cy += this.pos[n * 3 + 1];
            cz += this.pos[n * 3 + 2];
        }
        cx /= 27;
        cy /= 27;
        cz /= 27;
        let v = 0;
        for (const t of HULL) {
            const a = t.a * 3;
            const b = (t.flip ? t.c : t.b) * 3;
            const c = (t.flip ? t.b : t.c) * 3;
            const ax = this.pos[a] - cx;
            const ay = this.pos[a + 1] - cy;
            const az = this.pos[a + 2] - cz;
            const bx = this.pos[b] - cx;
            const by = this.pos[b + 1] - cy;
            const bz = this.pos[b + 2] - cz;
            const ccx = this.pos[c] - cx;
            const ccy = this.pos[c + 1] - cy;
            const ccz = this.pos[c + 2] - cz;
            v += ax * (by * ccz - bz * ccy) - ay * (bx * ccz - bz * ccx) + az * (bx * ccy - by * ccx);
        }
        return v / 6;
    }
    /** Volume of the undeformed full lattice. */
    static REST_VOLUME = (2 * CELL) ** 3;
    step(dt, env, sink) {
        void sink;
        // The rest shape grows or shrinks towards the fill level.
        const target = Sack.scaleFor(this.fill);
        this.scale += (target - this.scale) * Math.min(1, dt * 6);
        const sub = 2;
        const h = dt / sub;
        for (let s = 0; s < sub; s++) {
            for (let n = 0; n < 27; n++) {
                for (let c = 0; c < 3; c++) {
                    const k = n * 3 + c;
                    const x = this.pos[k];
                    const v = (x - this.prev[k]) * 0.99;
                    this.prev[k] = x;
                    this.pos[k] = x + v + ((c === 1 ? -env.gravity : 0) + env.wind[c] * 0.1) * h * h;
                }
            }
            this.matchShape(0.45);
            this.applyStrap();
            for (let n = 0; n < 27; n++)
                groundClamp(this.pos, this.prev, n, env.ground + 0.02);
        }
        this.drops.step(dt, env.gravity, () => {
            if (this.ice)
                this.ice.size = Math.min(1.1, this.ice.size + 0.006);
        });
    }
    applyStrap() {
        const top = idx(1, 2, 1) * 3;
        const dx = this.pos[top] - this.anchor[0];
        const dy = this.pos[top + 1] - this.anchor[1];
        const dz = this.pos[top + 2] - this.anchor[2];
        const d = Math.hypot(dx, dy, dz);
        if (d > STRAP) {
            const f = (d - STRAP) / d;
            // The whole sack is pulled, the strap never stretches.
            for (let n = 0; n < 27; n++) {
                this.pos[n * 3] -= dx * f * 0.5;
                this.pos[n * 3 + 1] -= dy * f * 0.5;
                this.pos[n * 3 + 2] -= dz * f * 0.5;
            }
            this.pos[top] -= dx * f * 0.5;
            this.pos[top + 1] -= dy * f * 0.5;
            this.pos[top + 2] -= dz * f * 0.5;
        }
    }
    /** Shape matching: pull every particle towards the best rotated and moved copy of the rest shape. */
    matchShape(alpha) {
        let cx = 0;
        let cy = 0;
        let cz = 0;
        for (let n = 0; n < 27; n++) {
            cx += this.pos[n * 3];
            cy += this.pos[n * 3 + 1];
            cz += this.pos[n * 3 + 2];
        }
        cx /= 27;
        cy /= 27;
        cz /= 27;
        // A = sum p_i q_i^T (p centred, q the unscaled rest offset; the scale only matters for the goals).
        const A = [0, 0, 0, 0, 0, 0, 0, 0, 0];
        for (let n = 0; n < 27; n++) {
            const px = this.pos[n * 3] - cx;
            const py = this.pos[n * 3 + 1] - cy;
            const pz = this.pos[n * 3 + 2] - cz;
            const qx = this.q[n * 3];
            const qy = this.q[n * 3 + 1];
            const qz = this.q[n * 3 + 2];
            A[0] += px * qx;
            A[1] += px * qy;
            A[2] += px * qz;
            A[3] += py * qx;
            A[4] += py * qy;
            A[5] += py * qz;
            A[6] += pz * qx;
            A[7] += pz * qy;
            A[8] += pz * qz;
        }
        const R = this.rotation(A);
        for (let n = 0; n < 27; n++) {
            const qx = this.q[n * 3] * this.scale;
            const qy = this.q[n * 3 + 1] * this.scale;
            const qz = this.q[n * 3 + 2] * this.scale;
            const gx = cx + R[0] * qx + R[1] * qy + R[2] * qz;
            const gy = cy + R[3] * qx + R[4] * qy + R[5] * qz;
            const gz = cz + R[6] * qx + R[7] * qy + R[8] * qz;
            this.pos[n * 3] += (gx - this.pos[n * 3]) * alpha;
            this.pos[n * 3 + 1] += (gy - this.pos[n * 3 + 1]) * alpha;
            this.pos[n * 3 + 2] += (gz - this.pos[n * 3 + 2]) * alpha;
        }
    }
    /** Rotation part of the 3x3 matrix A (row major) by iterating a quaternion, warm started from the last step. */
    rotation(A) {
        const q = this.quat;
        let R = quatToMat(q);
        for (let it = 0; it < 8; it++) {
            R = quatToMat(q);
            // omega = (sum R_col x A_col) / |sum R_col . A_col|
            let ox = 0;
            let oy = 0;
            let oz = 0;
            let dot = 0;
            for (let c = 0; c < 3; c++) {
                const rx = R[c];
                const ry = R[3 + c];
                const rz = R[6 + c];
                const ax = A[c];
                const ay = A[3 + c];
                const az = A[6 + c];
                ox += ry * az - rz * ay;
                oy += rz * ax - rx * az;
                oz += rx * ay - ry * ax;
                dot += rx * ax + ry * ay + rz * az;
            }
            const f = 1 / (Math.abs(dot) + 1e-9);
            ox *= f;
            oy *= f;
            oz *= f;
            const w = Math.hypot(ox, oy, oz);
            if (w < 1e-9)
                break;
            const s = Math.sin(w / 2) / w;
            const dq = [ox * s, oy * s, oz * s, Math.cos(w / 2)];
            const nx = dq[3] * q[0] + dq[0] * q[3] + dq[1] * q[2] - dq[2] * q[1];
            const ny = dq[3] * q[1] - dq[0] * q[2] + dq[1] * q[3] + dq[2] * q[0];
            const nz = dq[3] * q[2] + dq[0] * q[1] - dq[1] * q[0] + dq[2] * q[3];
            const nw = dq[3] * q[3] - dq[0] * q[0] - dq[1] * q[1] - dq[2] * q[2];
            const len = Math.hypot(nx, ny, nz, nw) || 1;
            q[0] = nx / len;
            q[1] = ny / len;
            q[2] = nz / len;
            q[3] = nw / len;
        }
        return quatToMat(q);
    }
    hit(p, cause, sink) {
        void cause;
        if (this.broken)
            return false;
        this.hits++;
        this.fill = Math.max(0, 1 - this.hits / this.durability);
        const near = this.nearest(p).idx * 3;
        if (!this.ice)
            this.ice = sink.add({ part: 'sack', kind: 'ice', x: this.pos[near], y: 0, z: this.pos[near + 2], size: 0.1 });
        for (let i = 0; i < 14; i++)
            this.drops.emit(this.pos[near], this.pos[near + 1], this.pos[near + 2], (Math.random() - 0.5) * 1.5, Math.random() * 1.2, (Math.random() - 0.5) * 1.5);
        if (this.fill <= 0)
            this.broken = true;
        return true;
    }
    nearest(p) {
        return nearestParticle(this.pos, p);
    }
    status() {
        return this.broken ? 'empty' : `${Math.round(this.fill * 100)} % full`;
    }
}
function quatToMat(q) {
    const [x, y, z, w] = q;
    return [
        1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w),
        2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w),
        2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y),
    ];
}
