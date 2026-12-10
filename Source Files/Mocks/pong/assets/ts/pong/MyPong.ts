import { images } from "./resources";
import { Pong, Config, PlayerNumber, type Scores } from "ts-pong/src/pong/Pong";

import { Ball } from "ts-pong/src/pong/Ball";
import { Court } from "ts-pong/src/pong/Court";
import { Menu } from "ts-pong/src/pong/Menu";
import { Paddle } from "ts-pong/src/pong/Paddle";

const speedDevider = 8;
const runningCheckInterval = 500;

const MyConfig = {
  width: Config.width,
  height: Config.height,
  wallWidth: Config.wallWidth,
  paddleWidth: Config.paddleWidth,
  paddleHeight: Config.paddleHeight,
  paddleSpeed: Config.paddleSpeed / speedDevider,
  ballSpeed: Config.ballSpeed / speedDevider,
  ballAccel: Config.ballAccel,
  ballRadius: Config.ballRadius,
  playSounds: false,
  showFootprints: Config.showFootprints,
  showPredications: Config.showPredications
} as const;

/* The Pong internals consumed by this subclass are private in ts-pong -
   mirror their types instead of reaching through `as any`. */
interface PongInternals {
  _scores: Scores;
  _playing: boolean;
  _menu: Menu;
  _court: Court;
  _leftPaddle: Paddle;
  _rightPaddle: Paddle;
  _ball: Ball;
  _playSounds: boolean;
}

export class MyPong extends Pong {
  //private _menu: Menu;
  public stopped: boolean = false;
  public canvas: HTMLCanvasElement;

  private get internals(): PongInternals {
    return this as unknown as PongInternals;
  }

  constructor(canvas: HTMLCanvasElement) {
    super();
    this.internals._playSounds = false;
    this.canvas = canvas;

    const paddleOptions = {
      paddleWidth: MyConfig.paddleWidth,
      paddleHeight: MyConfig.paddleHeight,
      paddleSpeed: MyConfig.paddleSpeed,
      wallWidth: MyConfig.wallWidth,
      height: MyConfig.height,
      width: MyConfig.width,
      showPredictions: MyConfig.showPredications
    };
    this.internals._leftPaddle = new Paddle(
      Object.assign({}, paddleOptions, {
        rightHandSide: false
      })
    );
    this.internals._rightPaddle = new Paddle(
      Object.assign({}, paddleOptions, {
        rightHandSide: true
      })
    );
    this.internals._ball = new Ball({
      ballRadius: MyConfig.ballRadius,
      width: MyConfig.width,
      height: MyConfig.height,
      wallWidth: MyConfig.wallWidth,
      ballSpeed: MyConfig.ballSpeed,
      ballAccel: MyConfig.ballAccel,
      footprints: MyConfig.showFootprints
    });

    this.internals._court = new Court({
      width: MyConfig.width,
      height: MyConfig.height,
      wallWidth: MyConfig.wallWidth
    });

    /* See https://stackoverflow.com/a/72510449 */
    this.internals._menu = new Menu({
      images: images,
      width: MyConfig.width,
      wallWidth: MyConfig.wallWidth
    });
  }

  goal(playerNumber: PlayerNumber) {
    this.sounds("goal");
    this.internals._scores[playerNumber] += 1;
    if (this.internals._scores[playerNumber] == 9) {
      this.internals._menu.declareWinner(playerNumber);
      this.stop();
      this.stopped = false;
      console.debug(`Player ${playerNumber} won!`);
    } else {
      this.internals._ball.reset(playerNumber);
      this.internals._leftPaddle.setLevel(this.level(0));
      this.internals._rightPaddle.setLevel(this.level(1));
    }
  }

  continuousDemo() {
    this.stopped = false;
    setInterval(() => {
      const playing = this.internals._playing;
      if (!playing && !this.stopped) {
        console.debug("(Re-)starting demo.");
        this.start(0);
        this.canvas.dispatchEvent(new CustomEvent("game-started"));
        this.canvas.classList.add("running");
        this.canvas.classList.remove("stopped");
      } else if (!playing && this.stopped) {
        console.debug("Restarting blocked");
      }
    }, runningCheckInterval);
  }

  stop() {
    this.internals._playing = false;
    this.stopped = true;
    this.internals._leftPaddle.setAuto(false);
    this.internals._rightPaddle.setAuto(false);
    this.canvas.dispatchEvent(new CustomEvent("game-stopped"));
    this.canvas.classList.remove("running");
    this.canvas.classList.add("stopped");
  }
}
