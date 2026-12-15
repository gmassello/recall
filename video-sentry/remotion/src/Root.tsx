import { CalculateMetadataFunction, Composition, staticFile } from "remotion";
import { Hook, HookProps, Shot } from "./Hook";

const DEFAULT_SIZE: [number, number, number] = [1920, 1080, 30];

const isRemote = (p: string) => /^https?:\/\//.test(p);

const imageSize = (src: string) =>
  new Promise<[number, number]>((resolve, reject) => {
    const img = new Image();
    img.onload = () => resolve([img.naturalWidth, img.naturalHeight]);
    img.onerror = () => reject(new Error(`cannot load ${src}`));
    img.src = isRemote(src) ? src : staticFile(src);
  });

const withSizes = async (shots: Shot[]) =>
  Promise.all(
    shots.map(async (s) => (s.image && (s.box || s.focus) ? { ...s, natural: await imageSize(s.image) } : s)),
  );

const calculateMetadata: CalculateMetadataFunction<HookProps> = async ({ props }) => {
  const [width, height, fps] = props.size ?? DEFAULT_SIZE;
  if (!props.shots?.length) throw new Error("hook.json has no shots");
  const durationInFrames = props.shots.reduce((n, s) => n + Math.round(s.seconds * fps), 0);
  return {
    width,
    height,
    fps,
    durationInFrames,
    props: { ...props, size: [width, height, fps], shots: await withSizes(props.shots) },
  };
};

export const RemotionRoot = () => (
  <Composition
    id="Hook"
    component={Hook}
    width={DEFAULT_SIZE[0]}
    height={DEFAULT_SIZE[1]}
    fps={DEFAULT_SIZE[2]}
    durationInFrames={1}
    defaultProps={{ shots: [{ seconds: 1, title: "REPLACE" }] } as HookProps}
    calculateMetadata={calculateMetadata}
  />
);
