import {renderVideo} from '@revideo/renderer';

// outFile is relative to ./output, which the renderer creates. An absolute path here makes it
// write output/<the whole absolute path> and then fail to find its own file - learned the hard way.
const out = await renderVideo({
  projectFile: './src/project.tsx',
  settings: {
    outFile: 'revideo-test.mp4',
    workers: 1,
    logProgress: true,
    // the renderer's own settings win over makeProject's, so the frame size is set here
    projectSettings: {size: {x: 1080, y: 1920}, fps: 30},
  },
});
console.log('rendered:', out);
