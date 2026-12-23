// Same-origin API, no model keys in the browser. Only the account bearer is used.
export class ApiError extends Error {
  constructor(message, status, code) { super(message); this.status = status; this.code = code; }
}
async function check(response) {
  if (response.ok) return response;
  let message = `Request failed (HTTP ${response.status})`, code;
  try {
    const {detail} = await response.json();
    if (typeof detail === 'string') message = detail;
    else if (Array.isArray(detail)) message = detail.map(item => `${item.loc.at(-1)}: ${item.msg}`).join('; ');
    else if (detail?.message) { message = detail.message; code = detail.code; }
  } catch { /* do not expose arbitrary server HTML */ }
  throw new ApiError(message, response.status, code);
}
export async function api(path, token, method='GET', body, signal) {
  const response = await check(await fetch(path, {
    method, signal, cache: 'no-store',
    headers: {...(token ? {Authorization: 'Bearer '+token} : {}), ...(body !== undefined ? {'Content-Type':'application/json'} : {})},
    ...(body !== undefined ? {body: JSON.stringify(body)} : {})
  }));
  return response.status === 204 ? null : response.json();
}
export async function chatStream(token, body, onEvent, signal) {
  const response = await check(await fetch('/api/chat/stream', {
    method:'POST', signal, cache:'no-store', headers:{Authorization:'Bearer '+token,'Content-Type':'application/json',Accept:'text/event-stream'},
    body: JSON.stringify(body)
  }));
  if (!response.body) throw new Error('Streaming is unavailable in this browser.');
  const reader = response.body.getReader(), decoder = new TextDecoder();
  let buffer = '', final;
  function handle(block) {
    let event='message', lines=[];
    for (const line of block.split(/\r?\n/)) {
      if (line.startsWith('event:')) event=line.slice(6).trim();
      if (line.startsWith('data:')) lines.push(line.slice(5).trimStart());
    }
    if (!lines.length) return;
    const data = JSON.parse(lines.join('\n'));
    onEvent(event,data);
    if (event === 'final') final = data;
    if (event === 'error') throw new Error(data.message || 'Genie could not finish.');
  }
  try {
    while (true) {
      const {done,value} = await reader.read();
      buffer += decoder.decode(value, {stream: !done});
      let match;
      while ((match=/\r?\n\r?\n/.exec(buffer))) {
        const block=buffer.slice(0,match.index);
        buffer=buffer.slice(match.index+match[0].length);
        handle(block);
      }
      if (done) break;
    }
    if (!final) throw new Error('Connection ended before Genie completed. Check your cart and orders before retrying.');
    return final;
  } finally {try {await reader.cancel();} catch {} reader.releaseLock();}
}
