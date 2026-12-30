// Minimal WASI preview 1 for the Blood stdio entry. Every event gets fresh linear memory.
// There are no filesystem, environment, clock or network imports.
async function transform(module, plan, event) {
  const input = new TextEncoder().encode(JSON.stringify(plan) + "\n" + JSON.stringify(event) + "\n");
  if (input.length > 96000) throw new Error("Please try a smaller event.");
  let cursor = 0, stdout = "", stderr = "", memory;
  const exit = {};
  const decoder = new TextDecoder();
  const wasi = {
    fd_read(fd, addr, count, size) {
      if (fd !== 0) return 8;
      const view = new DataView(memory.buffer);
      const start = cursor;
      for (let i=0; i<count && cursor<input.length; i++) {
        const pos = view.getUint32(addr+8*i, true);
        const len = Math.min(input.length-cursor, view.getUint32(addr+8*i+4, true));
        new Uint8Array(memory.buffer, pos, len).set(input.subarray(cursor,cursor+len));
        cursor += len;
      }
      view.setUint32(size, cursor-start, true);
      return 0;
    },
    fd_write(fd, addr, count, size) {
      if (fd !== 1 && fd !== 2) return 8;
      const view = new DataView(memory.buffer);
      let total = 0;
      for (let i=0; i<count; i++) {
        const pos = view.getUint32(addr+8*i,true);
        const len = view.getUint32(addr+8*i+4,true);
        const chunk = decoder.decode(new Uint8Array(memory.buffer,pos,len), {stream:true});
        if (fd === 1) stdout += chunk;
        else stderr += chunk;
        total += len;
      }
      view.setUint32(size,total,true);
      return 0;
    },
    proc_exit(code) { exit.code = code; throw exit; }
  };
  const instance = await WebAssembly.instantiate(module, {wasi_snapshot_preview1: wasi});
  memory = instance.exports.memory;
  try {
    instance.exports._start();
  } catch (e) {
    if (e !== exit || exit.code !== 0) throw new Error("Blood could not map this event. Check required fields, types and array items.");
  }
  if (!stdout) throw new Error("No mapped event. Check the input against the sample.");
  return stdout + decoder.decode();
}

if (typeof module !== "undefined") module.exports = transform;
