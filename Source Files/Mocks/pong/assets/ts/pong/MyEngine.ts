import { Engine, Game, IGameOptions } from "ts-pong/src/engine/Engine";
import { PartialBy } from "ts-pong/src/utils";

export interface MyIGameOptions extends IGameOptions {
  hz: number;
}

/* The Engine internals consumed by this subclass are private in ts-pong -
   mirror their types instead of reaching through `as any`. */
interface EngineInternals {
  _options: PartialBy<MyIGameOptions, "canvasElementId"> & { devicePixels?: boolean };
  _interval: number;
  _width: number;
  _height: number;
  _front: HTMLCanvasElement;
  _back: HTMLCanvasElement;
  _front2d: CanvasRenderingContext2D;
  _back2d: CanvasRenderingContext2D;
}

export class MyEngine extends Engine {
  hz: number;
  devicePixels: boolean;

  private get internals(): EngineInternals {
    return this as unknown as EngineInternals;
  }

  constructor(game: Game, options?: PartialBy<MyIGameOptions, "canvasElementId">) {
    super(game, options);
    if ("hz" in this.internals._options) {
      this.hz = this.internals._options.hz;
      this.internals._interval = 1000.0 / this.hz;
      console.debug(`Setting interval to ${this.internals._interval}, ${this.hz}Hz`);
    }
    if ("devicePixels" in this.internals._options) {
      this.devicePixels = this.internals._options.devicePixels;
      const ratio = window.devicePixelRatio;

      this.internals._front.width = this.internals._back.width = this.internals._width * ratio;
      this.internals._front.height = this.internals._back.height = this.internals._height * ratio;

      this.internals._front2d.imageSmoothingEnabled = false;
      this.internals._back2d.imageSmoothingEnabled = false;

      /*
      this.internals._front2d.scale(ratio);
      this.internals._back2d.scale(ratio);
      */

      console.debug(`Enabled device pixels`);
    }

    //this.internals._interval = 1000.0 / (this.internals._options.fps * 4);
  }
}
