/**
 * chop-shop runtime for soft parts.
 *
 * Reads a cut model (the glTF JSON of a .glb made with chop-shop), finds the parts that carry a soft role (rope, sack, canopy, hose,
 * sling) and hangs the matching simulation on each of them. Pure maths, no three.js, no DOM: the caller reads `positions(name)`
 * each frame and draws or skins whatever it likes.
 *
 * How a part is recognised (first match wins):
 *   1. `node.extras.role` (chop-shop writes the role of every part there),
 *   2. the node name equals a soft role or starts with `<role>_` (e.g. `rope_left`, `hose_pump`),
 *   3. the `roles` option of `readSoftSpecs` (name -> role), for models cut before the roles existed.
 *
 * Units: each simulation runs at its own size (rope 3, canopy 2.4, ...). Each part gets a scale so the simulated part is as large as the
 * part's cut mesh (bounding box); everything the caller sees is in model units. Gravity and wind are not scaled with it: a small part swings
 * as slowly as a big one. Rotation and scale of the nodes are ignored (cuts carry translations only); the anchor is the part's own pivot,
 * its parent node is the host that moves it (`follow`).
 *
 * Not covered: skinning a mesh onto the simulated points (the caller draws), and a clip playing at the same time as `follow`.
 */
import { Canopy } from './canopy.js';
import { Hose } from './hose.js';
import { Rope } from './rope.js';
import { Sack } from './sack.js';
import { Sling } from './sling.js';
export const SOFT_ROLES = ['rope', 'sack', 'canopy', 'hose', 'sling'];
export function isSoftRole(role) {
    return typeof role === 'string' && SOFT_ROLES.includes(role);
}
const add3 = (a, b) => [a[0] + (b?.[0] ?? 0), a[1] + (b?.[1] ?? 0), a[2] + (b?.[2] ?? 0)];
function roleOf(node, roles) {
    const name = node.name ?? '';
    if (isSoftRole(node.extras?.role))
        return node.extras.role;
    for (const r of SOFT_ROLES)
        if (name === r || name.startsWith(`${r}_`))
            return r;
    const mapped = roles?.[name];
    return isSoftRole(mapped) ? mapped : null;
}
/** Soft parts of a cut model: role, parent, pivot and mesh bounds, in model units. */
export function readSoftSpecs(gltf, opts = {}) {
    const parentOf = new Map();
    gltf.nodes.forEach((n, i) => n.children?.forEach((c) => parentOf.set(c, i)));
    const world = (i) => {
        const own = gltf.nodes[i].translation;
        const up = parentOf.get(i);
        return add3(up === undefined ? [0, 0, 0] : world(up), own);
    };
    const out = [];
    gltf.nodes.forEach((node, i) => {
        const role = roleOf(node, opts.roles);
        if (!role)
            return;
        const anchor = world(i);
        const min = [Infinity, Infinity, Infinity];
        const max = [-Infinity, -Infinity, -Infinity];
        const mesh = node.mesh === undefined ? undefined : gltf.meshes?.[node.mesh];
        for (const prim of mesh?.primitives ?? []) {
            const acc = prim.attributes.POSITION === undefined ? undefined : gltf.accessors?.[prim.attributes.POSITION];
            if (!acc?.min || !acc.max)
                continue;
            for (let c = 0; c < 3; c++) {
                min[c] = Math.min(min[c], anchor[c] + acc.min[c]);
                max[c] = Math.max(max[c], anchor[c] + acc.max[c]);
            }
        }
        // A part without a mesh (empty node) gets a small default box around its pivot.
        if (!Number.isFinite(min[0]))
            for (let c = 0; c < 3; c++)
                ((min[c] = anchor[c] - 0.05), (max[c] = anchor[c] + 0.05));
        const up = parentOf.get(i);
        out.push({ name: node.name ?? `node${i}`, role, parent: up === undefined ? null : (gltf.nodes[up].name ?? null), anchor, min, max });
    });
    return out;
}
/** Nominal size of each simulation (longest side), used to scale it to the cut mesh. */
const REF = { rope: 3, sling: 1.6, sack: 1.5, canopy: 2.4, hose: 3.2 };
/** Height the simulated anchor sits above the sim ground, so a part hanging below its pivot never crosses the clamp of the anchor. */
const BASE = 12;
const NO_GROUND = -1e6;
function make(role, anchor, spec, scale, durability) {
    switch (role) {
        case 'rope':
            return new Rope(anchor, durability);
        case 'sling':
            return new Sling(anchor, durability);
        case 'sack':
            return new Sack(anchor, durability);
        case 'canopy':
            return new Canopy(anchor, durability);
        case 'hose': {
            // Nozzle at the corner of the mesh box that lies farthest from the pivot (in the xy plane, where the simulation lives).
            const far = [0, 0, 0];
            let best = -1;
            for (const x of [spec.min[0], spec.max[0]])
                for (const y of [spec.min[1], spec.max[1]]) {
                    const d = Math.hypot(x - spec.anchor[0], y - spec.anchor[1]);
                    if (d > best) {
                        best = d;
                        far[0] = x;
                        far[1] = y;
                    }
                }
            far[2] = spec.anchor[2];
            const off = best < 1e-6 ? [REF.hose, 0, 0] : [(far[0] - spec.anchor[0]) / scale, (far[1] - spec.anchor[1]) / scale, 0];
            return new Hose(anchor, [anchor[0] + off[0], anchor[1] + off[1], anchor[2]], durability);
        }
    }
}
export class SoftRig {
    names = [];
    /** Traces left in the world since the last `repair()`, in model units. */
    traces = [];
    /** Called for every new trace (model units). */
    onTrace = null;
    time = 0;
    windOn;
    parts = new Map();
    rocks;
    groundY;
    nextId = 1;
    current = null;
    constructor(specs, opts = {}) {
        this.rocks = opts.rocks ?? [];
        this.groundY = opts.ground ?? null;
        this.windOn = opts.wind ?? true;
        for (const spec of specs) {
            const ext = Math.max(spec.max[0] - spec.min[0], spec.max[1] - spec.min[1], spec.max[2] - spec.min[2], 1e-3);
            // The hose is scaled by its span (pivot to far corner) so the nozzle ends where the mesh ends.
            const span = Math.max(Math.hypot(spec.max[0] - spec.min[0], spec.max[1] - spec.min[1]), 1e-3);
            const scale = Math.max(spec.role === 'hose' ? span / REF.hose : ext / REF[spec.role], 1e-4);
            const anchor = [spec.anchor[0] / scale, BASE + spec.anchor[1] / scale, spec.anchor[2] / scale];
            const sim = make(spec.role, anchor, spec, scale, opts.durability ?? 4);
            const env = {
                gravity: 9.8,
                wind: [0, 0, 0],
                ground: this.groundY === null ? NO_GROUND : BASE + this.groundY / scale,
                rock: { x: 0, y: -1e6, z: 0, r: 0 },
            };
            this.parts.set(spec.name, { spec, sim, scale, env, out: new Float64Array(sim.pos.length), rockCooldown: 0, burnLeft: null });
            this.names.push(spec.name);
        }
    }
    add(t) {
        const inst = this.current;
        const trace = { ...t, id: this.nextId++ };
        if (inst) {
            // Sim units to model units. ice/rag traces carry y 0 = "on the ground".
            const grounded = t.kind === 'ice' || t.kind === 'rag';
            trace.x = t.x * inst.scale;
            trace.y = grounded ? (this.groundY ?? inst.spec.min[1]) : (t.y - BASE) * inst.scale;
            trace.z = t.z * inst.scale;
            if (t.kind === 'ice')
                trace.size = t.size * inst.scale;
            if (t.kind === 'rag')
                trace.size = t.size * inst.scale * inst.scale;
        }
        this.traces.push(trace);
        if (inst)
            this.onTrace?.({ ...trace, name: inst.spec.name });
        return trace;
    }
    get(name) {
        const inst = this.parts.get(name);
        if (!inst)
            throw new Error(`no soft part "${name}"`);
        return inst;
    }
    /** Carries a part to a new pivot position (model units), e.g. when the host moved. */
    setAnchor(name, p) {
        const i = this.get(name);
        i.sim.setAnchor(p[0] / i.scale, BASE + p[1] / i.scale);
        i.sim.anchor[2] = p[2] / i.scale;
    }
    /** Moves every soft part whose parent node is `parent` by `delta` (model units). */
    follow(parent, delta) {
        for (const i of this.parts.values()) {
            if (i.spec.parent !== parent)
                continue;
            this.setAnchor(i.spec.name, [
                (i.sim.anchor[0] * i.scale) + delta[0],
                (i.sim.anchor[1] - BASE) * i.scale + delta[1],
                i.sim.anchor[2] * i.scale + delta[2],
            ]);
        }
    }
    step(dt) {
        this.time += dt;
        const w = this.windOn ? 1 : 0;
        const t = this.time;
        for (const inst of this.parts.values()) {
            inst.env.wind = [w * (0.9 * Math.sin(t * 0.7) + 0.4 * Math.sin(t * 2.1 + 1)), 0, w * 0.25 * Math.sin(t * 1.3)];
            this.current = inst;
            inst.sim.step(dt, inst.env, this);
            this.rockContact(inst, dt);
            if (inst.burnLeft !== null) {
                if (inst.sim.broken)
                    inst.burnLeft = null;
                else if (inst.burnLeft - dt <= 0) {
                    const c = inst.sim.nearest([inst.sim.anchor[0], inst.sim.anchor[1] - 1, inst.sim.anchor[2]]);
                    inst.sim.hit([inst.sim.pos[c.idx * 3], inst.sim.pos[c.idx * 3 + 1], inst.sim.pos[c.idx * 3 + 2]], 'fire', this);
                    inst.burnLeft = 0.6;
                }
                else
                    inst.burnLeft -= dt;
            }
            this.current = null;
        }
    }
    rockContact(inst, dt) {
        inst.rockCooldown = Math.max(0, inst.rockCooldown - dt);
        const pos = inst.sim.pos;
        const prev = inst.sim.prev;
        for (const rock of this.rocks) {
            const r = rock.r / inst.scale;
            const rx = rock.x / inst.scale;
            const ry = BASE + rock.y / inst.scale;
            const rz = rock.z / inst.scale;
            for (let i = 0; i < pos.length / 3; i++) {
                const k = i * 3;
                const dx = pos[k] - rx;
                const dy = pos[k + 1] - ry;
                const dz = pos[k + 2] - rz;
                const d = Math.hypot(dx, dy, dz);
                if (d >= r)
                    continue;
                const speed = Math.hypot(pos[k] - prev[k], pos[k + 1] - prev[k + 1], pos[k + 2] - prev[k + 2]) / dt;
                const f = r / (d || 1e-9);
                const sx = rx + dx * f - pos[k];
                const sy = ry + dy * f - pos[k + 1];
                const sz = rz + dz * f - pos[k + 2];
                pos[k] += sx;
                pos[k + 1] += sy;
                pos[k + 2] += sz;
                prev[k] += sx;
                prev[k + 1] += sy;
                prev[k + 2] += sz;
                if (speed > 0.8 && inst.rockCooldown === 0 && !inst.sim.broken) {
                    inst.sim.hit([pos[k], pos[k + 1], pos[k + 2]], 'terrain', this);
                    inst.rockCooldown = 0.8;
                }
            }
        }
    }
    /** One damage step at a model-space point. Returns false when the part can take no more. */
    hit(name, point, cause) {
        const i = this.get(name);
        this.current = i;
        const ok = i.sim.hit([point[0] / i.scale, BASE + point[1] / i.scale, point[2] / i.scale], cause, this);
        this.current = null;
        return ok;
    }
    /** Fire on or off for a part (each tick of it is one `fire` hit). Returns the new state. */
    toggleFire(name) {
        const i = this.get(name);
        i.burnLeft = i.burnLeft === null ? 0.6 : null;
        return i.burnLeft !== null;
    }
    /** Day in the village: everything is repaired, traces cleared. */
    repair() {
        for (const i of this.parts.values()) {
            const a = [...i.sim.anchor];
            i.sim.reset();
            // reset() puts the part back at its home pivot; keep it where the host is now.
            i.sim.anchor[0] = a[0];
            i.sim.anchor[1] = a[1];
            i.sim.anchor[2] = a[2];
            i.burnLeft = null;
            i.rockCooldown = 0;
        }
        this.traces.length = 0;
    }
    /** Current positions of a part's particles in model units (a view into a buffer that is rewritten by every call). */
    positions(name) {
        const i = this.get(name);
        const p = i.sim.pos;
        for (let k = 0; k < p.length; k += 3) {
            i.out[k] = p[k] * i.scale;
            i.out[k + 1] = (p[k + 1] - BASE) * i.scale;
            i.out[k + 2] = p[k + 2] * i.scale;
        }
        return i.out;
    }
    /** The simulation behind a part (for drawing details such as fray marks, fill or holes). */
    simOf(name) {
        return this.get(name).sim;
    }
    scaleOf(name) {
        return this.get(name).scale;
    }
    spec(name) {
        return this.get(name).spec;
    }
    status() {
        return this.names.map((name) => {
            const i = this.get(name);
            return {
                name,
                role: i.spec.role,
                hits: i.sim.hits,
                durability: i.sim.durability,
                broken: i.sim.broken,
                burning: i.burnLeft !== null,
                text: i.sim.status(),
            };
        });
    }
    /** True while every particle of every part is a finite number. */
    finite() {
        for (const i of this.parts.values())
            for (let k = 0; k < i.sim.pos.length; k++)
                if (!Number.isFinite(i.sim.pos[k]))
                    return false;
        return true;
    }
    idOf(name) {
        return this.get(name).sim.id;
    }
}
