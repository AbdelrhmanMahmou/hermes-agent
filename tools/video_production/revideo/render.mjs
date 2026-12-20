import {readFileSync} from 'node:fs';
import {renderVideo} from '@revideo/renderer';

// outFile is relative to ./output, which the renderer creates. An absolute path makes it write
// output/<the whole absolute path> and then fail to find its own file.
const spec = JSON.parse(readFileSync(new URL('./src/spec.json', import.meta.url), 'utf8'));
const name = process.argv[2] || 'spec-video.mp4';

const out = await renderVideo({
  projectFile: './src/spec-scene.tsx',
  settings: {
    outFile: name,
    workers: 1,
    logProgress: true,
    // the renderer's own settings win over makeProject's, so the size is set here too
    projectSettings: {size: spec.size ?? {x: 1080, y: 1920}, fps: spec.fps ?? 30},
  },
});
console.log('rendered:', out);
