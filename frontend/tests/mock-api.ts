import { type Page } from '@playwright/test';

export const stamp = new Date().toISOString();
export const sampleResult = {
  id: 'generated-result', filename: 'generated-study.webm', status: 'completed', model_loaded: true,
  dominant_class: 'Normal Activity', dominant_confidence: 0.91, prediction_count: 2, timestamp: stamp,
  duration: 0.43, frames_analyzed: 8, sequences_analyzed: 1,
  predictions: [{ class: 'Normal Activity', confidence: 0.91 }, { class: 'Fall', confidence: 0.09 }],
  video_info: { fps: 8, width: 128, height: 72, duration: 1 },
};

export async function mockApi(page: Page, { loaded = true, empty = false, failUpload = false, uploadDelay = 0 } = {}) {
  const calls: { method: string; path: string; contentType?: string; body: string | null; responded?: boolean }[] = [];
  let active = false;
  let results = empty ? [] : [{ ...sampleResult, model_loaded: loaded }];
  let sources = [{ id: 'approved', name: 'Approved fixture source', url: 'rtsp://fixture.invalid/approved',
    type: 'rtsp', status: 'disconnected' }];
  let events = empty ? [] : Array.from({ length: 12 }, (_, index) => ({
    id: 'event-' + index, detection_id: sampleResult.id, type: index % 2 ? 'Fall' : 'Fight',
    filename: 'generated-event-' + index + '.webm', severity: index % 2 ? 'medium' : 'high',
    timestamp: new Date(Date.now() - index * 1000).toISOString(), confidence: 0.74 + index / 100,
    acknowledged: false, acknowledged_at: null as string | null,
  }));
  await page.route(url => url.pathname.startsWith('/api/'), async route => {
    const request = route.request();
    const path = new URL(request.url()).pathname;
    const method = request.method();
    const call: typeof calls[number] = { method, path, contentType: request.headers()['content-type'], body: request.postData() };
    calls.push(call);
    const reply = (json: unknown, status = 200) => route.fulfill({ json, status });
    if (path === '/api/system/health') return reply({ status: 'healthy', service: 'Fixture Flask backend', version: '1.0.0', timestamp: stamp });
    if (path === '/api/system/status') return reply({ status: 'online', model_loaded: loaded, monitoring_active: active });
    if (path === '/api/analytics/model-info') return reply({ name: 'ConvLSTM_AnomalyDetector', type: 'ConvLSTM2D', loaded, total_parameters: null });
    if (path === '/api/detection/results') return reply({ results, total: results.length });
    if (path === '/api/detection/upload' && method === 'POST') {
      if (uploadDelay) await new Promise(resolve => setTimeout(resolve, uploadDelay));
      if (failUpload) return reply({ error: 'Unavailable', status: 'failed' }, 500);
      const generated = { ...sampleResult, id: 'uploaded-result' };
      call.responded = true;
      results = [generated, ...results];
      return reply(generated);
    }
    if (path.startsWith('/api/detection/results/') && method === 'DELETE') {
      results = results.filter(row => !path.endsWith(row.id));
      return reply({ message: 'Removed' });
    }
    if (path === '/api/alerts/') return reply({ alerts: events, total: events.length });
    if (path === '/api/alerts/stats') return reply({ unacknowledged: events.filter(row => !row.acknowledged).length });
    if (path.endsWith('/acknowledge') && method === 'PUT') {
      const id = path.split('/').at(-2);
      events = events.map(row => row.id === id ? { ...row, acknowledged: true, acknowledged_at: stamp } : row);
      return reply({ alert: events.find(row => row.id === id), message: 'Acknowledged' });
    }
    if (path === '/api/cameras/' && method === 'GET') return reply({ cameras: sources, total: sources.length });
    if (path === '/api/cameras/' && method === 'POST') {
      sources = [...sources, { ...request.postDataJSON(), id: 'new-source', status: 'disconnected' }];
      return reply({ camera: sources.at(-1) }, 201);
    }
    if (path.startsWith('/api/cameras/') && method === 'DELETE') {
      sources = sources.filter(source => !path.endsWith(source.id));
      return reply({ message: 'Removed' });
    }
    if (path === '/api/live/status') return reply({ active, source: active ? '0' : null, frame_count: active ? 8 : 0,
      started_at: active ? stamp : null, latest_result: active ? { class: 'Normal Activity', model_loaded: loaded,
        confidence: 0.82, frame: 8, timestamp: stamp } : null });
    if (path === '/api/live/start' && method === 'POST') { active = true; return reply({ status: 'active' }); }
    if (path === '/api/live/stop' && method === 'POST') { active = false; return reply({ status: 'inactive' }); }
    if (path === '/api/live/feed') return route.fulfill({ contentType: 'text/event-stream', body: 'data: {"heartbeat":true}\n\n' });
    return reply({ error: 'Not found' }, 404);
  });
  return calls;
}

export async function generatedVideo(page: Page, name = 'generated-study.webm') {
  const bytes = await page.evaluate(async () => {
    const canvas = document.createElement('canvas');
    canvas.width = 128; canvas.height = 72;
    const context = canvas.getContext('2d');
    if (!context) throw new Error('Canvas unavailable');
    const stream = canvas.captureStream(12);
    const recorder = new MediaRecorder(stream, { mimeType: 'video/webm' });
    const buffers: Blob[] = [];
    recorder.ondataavailable = event => buffers.push(event.data);
    const stop = new Promise<void>(resolve => { recorder.onstop = () => resolve(); });
    recorder.start();
    for (let frame = 0; frame < 6; frame += 1) {
      context.fillStyle = '#222'; context.fillRect(0, 0, 128, 72);
      context.fillStyle = '#ddd'; context.fillRect(frame * 9, 12, 20, 20);
      await new Promise(resolve => setTimeout(resolve, 90));
    }
    recorder.stop();
    await stop;
    stream.getTracks().forEach(track => track.stop());
    return Array.from(new Uint8Array(await new Blob(buffers, { type: 'video/webm' }).arrayBuffer()));
  });
  return { name, mimeType: 'video/webm', buffer: Buffer.from(bytes) };
}
