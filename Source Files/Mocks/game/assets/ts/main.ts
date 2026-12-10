import * as pc from 'playcanvas';

const model = '/models/wohnwasserturm.glb';

const canvas = document.getElementById('renderer') as HTMLCanvasElement;


// See https://github.com/playcanvas/engine/blob/main/README.md
const app = new pc.Application(canvas, {
    mouse: new pc.Mouse(canvas),
    touch: new pc.TouchDevice(canvas),
    elementInput: new pc.ElementInput(canvas),
    keyboard: new pc.Keyboard(window)
});

app.setCanvasFillMode(pc.FILLMODE_FILL_WINDOW);
app.setCanvasResolution(pc.RESOLUTION_AUTO);
window.addEventListener('resize', () => app.resizeCanvas());

app.start();

// Create a Player entity for physics and movement
const player = new pc.Entity('player');
player.addComponent('rigidbody', {
    type: 'dynamic',
    mass: 80,
    angularFactor: pc.Vec3.ZERO,
    friction: 0.5
});
player.addComponent('collision', {
    type: 'capsule',
    radius: 0.3,
    height: 1.8
});
player.setPosition(0, 2, 4);
app.root.addChild(player);

// Create the camera as a child of the player (eyes)
const camera = new pc.Entity('camera');
camera.addComponent('camera', {
    clearColor: new pc.Color(0.05, 0.05, 0.1)
});
camera.setLocalPosition(0, 0.6, 0); // Eye height relative to center
player.addChild(camera);

const light = new pc.Entity('light');
light.addComponent('light', {
    type: 'directional',
    intensity: 1.0,
    color: new pc.Color(0.8, 0.8, 0.9)
});
light.setEulerAngles(45, 30, 0);
app.root.addChild(light);

// Create floor with street texture
const canvas2d = document.createElement('canvas');
canvas2d.width = 512;
canvas2d.height = 512;
const ctx = canvas2d.getContext('2d');
if (ctx) {
    ctx.fillStyle = '#222';
    ctx.fillRect(0, 0, 512, 512);
    // Street noise
    for (let i = 0; i < 5000; i++) {
        ctx.fillStyle = Math.random() > 0.5 ? '#333' : '#111';
        ctx.fillRect(Math.random() * 512, Math.random() * 512, 2, 2);
    }
}
const floorTex = new pc.Texture(app.graphicsDevice, {
    source: canvas2d
});
const floorMat = new pc.StandardMaterial();
floorMat.diffuseMap = floorTex;
floorMat.update();

const floor = new pc.Entity('floor');
floor.addComponent('render', {
    type: 'box',
    material: floorMat
});
floor.setLocalScale(100, 0.2, 100);
floor.setPosition(0, -0.1, 0);
floor.addComponent('rigidbody', { type: 'static' });
floor.addComponent('collision', { type: 'box', halfExtents: new pc.Vec3(0.5, 0.5, 0.5) });
app.root.addChild(floor);

// Load the GLB model
app.assets.loadFromUrl(model, 'container', (err, asset) => {
    if (err) {
        console.error('Could not load asset: ', err);
        return;
    }
    // Instantiate the render entity from the loaded container resource
    const entity = asset.resource.instantiateRenderEntity();
    app.root.addChild(entity);

    // Scale the model to 33 meters height
    const meshInstances: pc.MeshInstance[] = [];
    const renders = entity.findComponents('render');
    renders.forEach((r) => meshInstances.push(...r.meshInstances));
    const models = entity.findComponents('model');
    models.forEach((m) => meshInstances.push(...m.meshInstances));

    if (meshInstances.length > 0) {
        const bbox = new pc.BoundingBox();
        bbox.copy(meshInstances[0].aabb);
        for (let i = 1; i < meshInstances.length; i++) {
            bbox.add(meshInstances[i].aabb);
        }
        const height = bbox.halfExtents.y * 2;
        if (height > 0) {
            const scale = 33 / height;
            entity.setLocalScale(scale, scale, scale);
        }

        renders.forEach((r) => {
            r.entity.addComponent('rigidbody', { type: 'static' });
            r.entity.addComponent('collision', { type: 'mesh' });
        });
    }
});

// Rain Effect
const rain = new pc.Entity('rain');
rain.addComponent('particlesystem', {
    numParticles: 2000,
    lifetime: 1.0,
    rate: 0.005,
    startSize: 0.02,
    startSizeVar: 0.01,
    velocity: new pc.Vec3(0, -20, 0),
    stretch: 4.0,
    emitterShape: pc.EMITTERSHAPE_BOX,
    emitterExtents: new pc.Vec3(15, 0, 15),
    alphaGraph: new pc.Curve([0, 0, 0.2, 0.6, 1, 0]),
    colorGraph: new pc.CurveSet([[0, 0.6], [0, 0.7], [0, 0.9]])
});
rain.setPosition(0, 10, 0);
app.root.addChild(rain);

// Walk/Fly Camera Controls
let pitch = 0;
let yaw = 0;
const speed = 5;

app.mouse.on(pc.EVENT_MOUSEDOWN, () => {
    app.mouse.enablePointerLock();
});

app.mouse.on(pc.EVENT_MOUSEMOVE, (e) => {
    if (pc.Mouse.isPointerLocked()) {
        pitch -= e.dy * 0.2;
        yaw -= e.dx * 0.2;
        
        // Clamp pitch to avoid flipping over
        pitch = pc.math.clamp(pitch, -89, 89);

        camera.setLocalEulerAngles(pitch, 0, 0);
        player.setLocalEulerAngles(0, yaw, 0);
    }
});

app.on('update', () => {
    player.rigidbody!.activate();
    const playerPos = player.getPosition();
    
    // Keep rain above player
    rain.setPosition(playerPos.x, 10, playerPos.z);

    let x = 0;
    let z = 0;
    if (app.keyboard.isPressed(pc.KEY_W) || app.keyboard.isPressed(pc.KEY_UP)) z += 1;
    if (app.keyboard.isPressed(pc.KEY_S) || app.keyboard.isPressed(pc.KEY_DOWN)) z -= 1;
    if (app.keyboard.isPressed(pc.KEY_A) || app.keyboard.isPressed(pc.KEY_LEFT)) x -= 1;
    if (app.keyboard.isPressed(pc.KEY_D) || app.keyboard.isPressed(pc.KEY_RIGHT)) x += 1;

    if (x !== 0 || z !== 0) {
        const forward = player.forward;
        const right = player.right;
        const move = new pc.Vec3();
        
        // Move relative to player facing (always horizontal)
        move.add2(forward.clone().mulScalar(z), right.clone().mulScalar(x));
        move.y = 0; 
        move.normalize().mulScalar(speed);
        
        const currentVel = player.rigidbody!.linearVelocity;
        move.y = currentVel.y;
        player.rigidbody!.linearVelocity = move;
    } else {
        const currentVel = player.rigidbody!.linearVelocity;
        player.rigidbody!.linearVelocity = new pc.Vec3(0, currentVel.y, 0);
    }
});