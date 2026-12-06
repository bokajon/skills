/**
 * Hose: a chain with content (water) between the host connector and a fixed nozzle. The first hit makes a leak at the hit segment, every further hit
 * widens it: the leak spills more and the nozzle spray gets less. Spilled water freezes where it lands: one ice patch trace that grows.
 */
import { Chain } from './rope.js';
import { Drops, groundClamp, nearestParticle } from './common.js';
export class Hose {
    id = 'hose';
    label = 'Hose';
    durability;
    hits = 0;
    broken = false;
    anchor;
    chain;
    /** The fixed connector the far end sits on. */
    nozzle;
    leakSeg = -1;
    leakFraction = 0;
    /** Drops that left the nozzle / the leak since the last reset (counters for the measurement). */
    nozzleEmitted = 0;
    leakEmitted = 0;
    nozzleDrops = new Drops(160);
    leakDrops = new Drops(160);
    ice = null;
    home;
    accNozzle = 0;
    accLeak = 0;
    constructor(anchor, nozzle, durability = 4, segments = 14, slack = 1.12) {
        this.home = [...anchor];
        this.anchor = [...anchor];
        this.nozzle = [...nozzle];
        this.durability = durability;
        const span = Math.hypot(nozzle[0] - anchor[0], nozzle[1] - anchor[1], nozzle[2] - anchor[2]);
        this.chain = new Chain(segments, (span * slack) / segments);
        this.chain.invM[0] = 0;
        this.chain.invM[segments] = 0;
        this.reset();
    }
    get pos() {
        return this.chain.pos;
    }
    get prev() {
        return this.chain.prev;
    }
    get length() {
        return this.chain.rest * this.chain.segments;
    }
    /** Share of the nominal flow that still leaves the nozzle. */
    get nozzleFlow() {
        return 1 - this.leakFraction;
    }
    reset() {
        this.hits = 0;
        this.broken = false;
        this.leakSeg = -1;
        this.leakFraction = 0;
        this.nozzleEmitted = 0;
        this.leakEmitted = 0;
        this.accNozzle = 0;
        this.accLeak = 0;
        this.ice = null;
        this.nozzleDrops.clear();
        this.leakDrops.clear();
        this.anchor = [...this.home];
        this.chain.layout(this.anchor, this.nozzle);
        // A little sag so the chain does not start stretched taut.
        for (let i = 1; i < this.chain.segments; i++) {
            const t = i / this.chain.segments;
            this.chain.pos[i * 3 + 1] -= 0.6 * Math.sin(Math.PI * t);
            this.chain.prev[i * 3 + 1] = this.chain.pos[i * 3 + 1];
        }
    }
    setAnchor(x, y) {
        // Never farther from the nozzle than the hose is long.
        const reach = this.length * 0.94;
        let nx = x;
        let ny = Math.max(0.6, y);
        const dx = nx - this.nozzle[0];
        const dy = ny - this.nozzle[1];
        const d = Math.hypot(dx, dy);
        if (d > reach) {
            nx = this.nozzle[0] + (dx / d) * reach;
            ny = this.nozzle[1] + (dy / d) * reach;
        }
        this.anchor[0] = nx;
        this.anchor[1] = ny;
    }
    step(dt, env, sink) {
        const sub = 2;
        const h = dt / sub;
        for (let s = 0; s < sub; s++) {
            this.chain.integrate(h, env, 0.99, 0.1);
            this.chain.pin(0, this.anchor);
            this.chain.pin(this.chain.segments, this.nozzle);
            this.chain.solve(24);
            this.chain.pin(0, this.anchor);
            this.chain.pin(this.chain.segments, this.nozzle);
            for (let i = 0; i < this.chain.n; i++)
                groundClamp(this.chain.pos, this.chain.prev, i, env.ground + 0.03);
        }
        // Spray: 60 drops a second at full flow.
        this.accNozzle += dt * 60 * this.nozzleFlow;
        while (this.accNozzle >= 1) {
            this.accNozzle -= 1;
            if (this.nozzleDrops.emit(this.nozzle[0], this.nozzle[1], this.nozzle[2], 2 + Math.random(), 1.5 + Math.random(), (Math.random() - 0.5) * 0.6))
                this.nozzleEmitted++;
        }
        if (this.leakSeg >= 0) {
            this.accLeak += dt * 60 * this.leakFraction;
            const k = this.leakSeg * 3;
            while (this.accLeak >= 1) {
                this.accLeak -= 1;
                if (this.leakDrops.emit(this.chain.pos[k], this.chain.pos[k + 1], this.chain.pos[k + 2], (Math.random() - 0.5) * 0.8, 0.3 + Math.random() * 0.4, (Math.random() - 0.5) * 0.8))
                    this.leakEmitted++;
            }
        }
        this.nozzleDrops.step(dt, env.gravity, () => { });
        this.leakDrops.step(dt, env.gravity, () => {
            if (this.ice)
                this.ice.size = Math.min(1.1, this.ice.size + 0.004);
        });
        void sink;
    }
    hit(p, cause, sink) {
        void cause;
        if (this.broken)
            return false;
        this.hits++;
        if (this.leakSeg < 0) {
            this.leakSeg = this.chain.nearestSegment(p);
            const k = this.leakSeg * 3;
            this.ice = sink.add({ part: 'hose', kind: 'ice', x: this.chain.pos[k], y: 0, z: this.chain.pos[k + 2], size: 0.12 });
        }
        this.leakFraction = (0.85 * this.hits) / this.durability;
        if (this.hits >= this.durability)
            this.broken = true;
        return true;
    }
    nearest(p) {
        return nearestParticle(this.chain.pos, p);
    }
    status() {
        return this.leakSeg < 0 ? 'tight' : `leaking, nozzle ${Math.round(this.nozzleFlow * 100)} %`;
    }
}
