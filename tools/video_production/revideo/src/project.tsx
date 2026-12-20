import {makeProject, createRef, easeOutCubic, waitFor, all} from '@revideo/core';
import {Layout, Rect, Txt, makeScene2D} from '@revideo/2d';

const scene = makeScene2D('title', function* (view) {
  const card = createRef<Rect>();
  const title = createRef<Txt>();
  const rule = createRef<Rect>();
  view.add(
    <Layout>
      <Rect
        ref={card}
        width={880}
        height={520}
        radius={48}
        fill={'#0c0e12'}
        stroke={'#00d1b2'}
        lineWidth={3}
        scale={0.94}
        opacity={0}
      />
      <Txt
        ref={title}
        text={'نمو المبيعات'}
        fontSize={96}
        fill={'#f5f6f8'}
        fontFamily={'Noto Sans Arabic, DejaVu Sans, sans-serif'}
        opacity={0}
        y={-40}
      />
      <Rect ref={rule} width={0} height={12} radius={6} fill={'#00d1b2'} y={120} />
    </Layout>,
  );

  yield* all(card().scale(1, 0.5, easeOutCubic), card().opacity(1, 0.4, easeOutCubic));
  yield* all(title().opacity(1, 0.6, easeOutCubic), title().y(0, 0.6, easeOutCubic));
  yield* rule().width(620, 0.7, easeOutCubic);
  yield* waitFor(0.8);
});

export default makeProject({
  scenes: [scene],
  settings: {size: {x: 1080, y: 1920}, fps: 30},
});
