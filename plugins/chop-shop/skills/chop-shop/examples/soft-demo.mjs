// Soft-part demo: runs the simulation for a model with a rope, a sack and a canopy and prints where the free ends are.
// Usage: node examples/soft-demo.mjs [model.glb]
// Without a file it builds a tiny glTF description in code, so the demo needs nothing but Node.js.
import { readFileSync } from 'node:fs'
import { glbJson, readSoftSpecs, SoftRig } from '../runtime/softrig.js'

const box = (min, max) => ({ min, max })
const synthetic = {
  nodes: [
    { name: 'body', children: [1, 2, 3], translation: [0, 0, 0] },
    { name: 'rope_a', mesh: 0, translation: [0, 2, 0], extras: { role: 'rope' } },
    { name: 'sack', mesh: 1, translation: [1, 2, 0], extras: { role: 'sack' } },
    { name: 'canopy_top', mesh: 2, translation: [-1, 2, 0], extras: { role: 'canopy' } },
  ],
  meshes: [0, 1, 2].map((i) => ({ primitives: [{ attributes: { POSITION: i } }] })),
  accessors: [box([-0.05, -1.5, -0.05], [0.05, 0, 0.05]), box([-0.4, -0.8, -0.4], [0.4, 0, 0.4]), box([-1, -0.3, -1], [1, 0, 1])],
}

const gltf = process.argv[2] ? glbJson(readFileSync(process.argv[2])) : synthetic
const specs = readSoftSpecs(gltf)
if (!specs.length) throw new Error('no soft parts found: give a part a soft role (rope, sack, canopy, hose, sling)')
const rig = new SoftRig(specs, { ground: 0, wind: true })

for (let frame = 1; frame <= 240; frame++) {
  rig.step(1 / 60)
  if (frame === 60) rig.follow('body', [0.5, 0, 0]) // the host moved: soft parts get dragged along
  if (frame % 80 === 0) {
    for (const name of rig.names) {
      const p = rig.positions(name)
      const n = p.length / 3 - 1
      console.log(`t=${(frame / 60).toFixed(2)}s ${name.padEnd(11)} free end at (${p[n * 3].toFixed(2)}, ${p[n * 3 + 1].toFixed(2)}, ${p[n * 3 + 2].toFixed(2)})`)
    }
  }
}
console.log('every position finite:', rig.finite())
