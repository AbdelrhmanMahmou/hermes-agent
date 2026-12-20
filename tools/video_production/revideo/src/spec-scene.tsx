import {all, createRef, easeOutCubic, makeProject, waitFor} from '@revideo/core';
import {Audio, Layout, Rect, Txt, makeScene2D} from '@revideo/2d';
import spec from './spec.json';

type Element = {kind: string; at?: [number, number]; size?: number; values?: number[]; number?: number};
type SceneSpec = {text: string; seconds: number; variant?: number; elements?: Element[]};

const data = spec as unknown as {
  scenes: SceneSpec[];
  fps?: number;
  size?: {x: number; y: number};
  audio?: string;
};
const W = data.size?.x ?? 1080;
const H = data.size?.y ?? 1920;

function sceneFor(entry: SceneSpec, index: number) {
  return makeScene2D(`scene-${index}`, function* (view) {
    const card = createRef<Rect>();
    const title = createRef<Txt>();
    const rule = createRef<Rect>();
    const bars = (entry.elements ?? []).filter(e => e.kind === 'bars');
    const barRefs = bars.map(() => createRef<Rect>());

    view.add(
      <Layout>
        {index === 0 && data.audio ? <Audio src={data.audio} /> : null}
        <Rect
          ref={card}
          width={W * 0.82}
          height={H * 0.34}
          radius={48}
          fill={'#0c0e12'}
          stroke={'#00d1b2'}
          lineWidth={3}
          y={index % 2 === 0 ? -H * 0.10 : -H * 0.22}
          scale={0.94}
          opacity={0}
        />
        <Txt
          ref={title}
          text={entry.text}
          fontSize={84}
          fill={'#f5f6f8'}
          fontFamily={'Noto Sans Arabic, DejaVu Sans, sans-serif'}
          width={W * 0.70}
          textAlign={'right'}
          direction={'rtl'}
          y={index % 2 === 0 ? -H * 0.10 : -H * 0.22}
          opacity={0}
        />
        <Rect ref={rule} width={0} height={12} radius={6} fill={'#00d1b2'} y={H * 0.10} />
        {bars.length
          ? bars[0].values?.map((value, barIndex) => (
              <Rect
                ref={barRefs[barIndex]}
                width={W * 0.05}
                height={0}
                radius={12}
                fill={'#00d1b2'}
                x={-W * 0.30 + barIndex * W * 0.075}
                y={H * 0.30}
              />
            ))
          : null}
      </Layout>,
    );

    yield* all(card().scale(1, 0.4, easeOutCubic), card().opacity(1, 0.35, easeOutCubic));
    yield* all(title().opacity(1, 0.5, easeOutCubic), title().y(card().y(), 0.5, easeOutCubic));
    yield* rule().width(W * 0.6, 0.5, easeOutCubic);

    if (bars.length && barRefs.length) {
      const values = bars[0].values ?? [];
      const peak = Math.max(...values, 1);
      yield* all(
        ...barRefs.map((bar, barIndex) =>
          bar().height((H * 0.22 * (values[barIndex] ?? 0)) / peak, 0.5, easeOutCubic),
        ),
      );
    }

    // The animation above is 1.4 s of yields (0.4 card + 0.5 title + 0.5 rule), plus 0.5 for
    // the bars. Counting anything else makes every scene short and the narration gets cut.
    const spent = 1.4 + (barRefs.length ? 0.5 : 0);
    yield* waitFor(Math.max(0.2, entry.seconds - spent));
  });
}

export default makeProject({
  scenes: data.scenes.map((entry, index) => sceneFor(entry, index)),
  settings: {size: {x: W, y: H}, fps: data.fps ?? 30},
});
