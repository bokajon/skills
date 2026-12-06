/**
 * Shared types and helpers of the soft-part simulations. Pure maths, no DOM, three dimensions (x right, y up, z depth).
 * Parts spring live, every hit makes them worse step by step, causes are enemy hit, terrain and fire, and traces stay behind until repair.
 */
export function nearestParticle(pos, p) {
    let best = -1;
    let bestD = Infinity;
    for (let i = 0; i < pos.length / 3; i++) {
        const dx = pos[i * 3] - p[0];
        const dy = pos[i * 3 + 1] - p[1];
        const dz = pos[i * 3 + 2] - p[2];
        const d = dx * dx + dy * dy + dz * dz;
        if (d < bestD) {
            bestD = d;
            best = i;
        }
    }
    return { idx: best, d2: bestD };
}
/** Droplets flying on ballistic paths; a landed one calls `onLand` and is gone. */
export class Drops {
    n = 0;
    p;
    v;
    cap;
    constructor(cap) {
        this.cap = cap;
        this.p = new Float64Array(cap * 3);
        this.v = new Float64Array(cap * 3);
    }
    emit(x, y, z, vx, vy, vz) {
        if (this.n >= this.cap)
            return false;
        const i = this.n++ * 3;
        this.p[i] = x;
        this.p[i + 1] = y;
        this.p[i + 2] = z;
        this.v[i] = vx;
        this.v[i + 1] = vy;
        this.v[i + 2] = vz;
        return true;
    }
    step(dt, gravity, onLand) {
        for (let k = 0; k < this.n; k++) {
            const i = k * 3;
            this.v[i + 1] -= gravity * dt;
            this.p[i] += this.v[i] * dt;
            this.p[i + 1] += this.v[i + 1] * dt;
            this.p[i + 2] += this.v[i + 2] * dt;
            if (this.p[i + 1] <= 0) {
                onLand(this.p[i], this.p[i + 2]);
                const last = --this.n * 3;
                for (let c = 0; c < 3; c++) {
                    this.p[i + c] = this.p[last + c];
                    this.v[i + c] = this.v[last + c];
                }
                k--;
            }
        }
    }
    clear() {
        this.n = 0;
    }
}
/** Keeps a verlet particle above the ground with some friction. */
export function groundClamp(pos, prev, i, ground) {
    const y = i * 3 + 1;
    if (pos[y] < ground) {
        pos[y] = ground;
        prev[y] = ground;
        prev[i * 3] += (pos[i * 3] - prev[i * 3]) * 0.5;
        prev[i * 3 + 2] += (pos[i * 3 + 2] - prev[i * 3 + 2]) * 0.5;
    }
}
export function isFinitePositions(pos) {
    for (let i = 0; i < pos.length; i++)
        if (!Number.isFinite(pos[i]))
            return false;
    return true;
}
