// chop-shop soft-part runtime, entry point. Import from here: `import { readSoftSpecs, SoftRig, glbJson } from './runtime/softrig.js'`.
export { readSoftSpecs, SoftRig, SOFT_ROLES, isSoftRole } from './chopshop.js'

/** The glTF JSON chunk of a .glb file (ArrayBuffer or Uint8Array), as `readSoftSpecs` wants it. three.js users can pass `gltf.parser.json` instead. */
export function glbJson(bytes) {
  const u8 = bytes instanceof Uint8Array ? bytes : new Uint8Array(bytes)
  const view = new DataView(u8.buffer, u8.byteOffset, u8.byteLength)
  if (view.getUint32(0, true) !== 0x46546c67) throw new Error('not a .glb file')
  const len = view.getUint32(12, true)
  if (view.getUint32(16, true) !== 0x4e4f534a) throw new Error('first chunk is not JSON')
  return JSON.parse(new TextDecoder().decode(u8.subarray(20, 20 + len)))
}
