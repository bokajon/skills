/**
 * Leather sling: a short band with a pouch at its free end. It is a Rope with fewer segments and a heavier end particle (the pouch).
 * The pouch does not lose its load per hit; add that rule yourself if your game needs it.
 */
import { Rope } from './rope.js';
export class Sling extends Rope {
    id = 'sling';
    label = 'Sling';
    constructor(anchor, durability = 4) {
        super(anchor, durability, 6, 1.6);
        // The pouch is the last particle: heavier than the rope tip, so the band swings like a loaded one.
        this.chain.invM[this.chain.segments] = 0.5;
    }
    hit(p, cause, sink) {
        const tagged = { add: (t) => sink.add({ ...t, part: 'sling' }) };
        return super.hit(p, cause, tagged);
    }
    status() {
        return this.broken ? 'torn' : `worn ${this.hits}/${this.durability}`;
    }
}
