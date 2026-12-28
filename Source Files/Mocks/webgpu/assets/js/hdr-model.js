import * as THREE from "three/src/Three.js";
import { GLTFLoader } from "three/examples/jsm/loaders/GLTFLoader.js";
import { OrbitControls } from "three/examples/jsm/controls/OrbitControls.js";
import WebGPURenderer from "three/src/renderers/webgpu/WebGPURenderer.js";
import { checkHDRCanvas, checkDynamicRangeHigh, checkWebGPUHDRCanvas, loadUltraHDRImageFromBytes } from "@projektemacher/hdr-canvas";

let scene, renderer, camera, controls, model;

const GLB_MAGIC = 0x46546c67;
const CHUNK_JSON = 0x4e4f534a;
const CHUNK_BIN = 0x004e4942;

function parseGlb(buffer) {
  const view = new DataView(buffer);
  if (buffer.byteLength < 20 || view.getUint32(0, true) !== GLB_MAGIC) {
    throw new Error("Not a GLB container");
  }
  let offset = 12;
  let json;
  let bin;
  while (offset + 8 <= buffer.byteLength) {
    const length = view.getUint32(offset, true);
    const type = view.getUint32(offset + 4, true);
    if (type === CHUNK_JSON) {
      json = JSON.parse(new TextDecoder().decode(new Uint8Array(buffer, offset + 8, length)));
    } else if (type === CHUNK_BIN) {
      bin = new DataView(buffer, offset + 8, length);
    }
    offset += 8 + length;
  }
  if (json === undefined) {
    throw new Error("GLB container is missing its JSON chunk");
  }
  return { json, bin };
}

async function extractGlbImages(buffer, modelUrl) {
  const { json, bin } = parseGlb(buffer);
  const result = [];
  const images = json.images ?? [];
  for (let index = 0; index < images.length; index++) {
    const image = images[index];
    let bytes;
    if (image.bufferView !== undefined) {
      const view = json.bufferViews?.[image.bufferView];
      const byteOffset = view?.byteOffset ?? 0;
      const byteLength = view?.byteLength ?? 0;
      if (bin !== undefined && byteOffset + byteLength <= bin.byteLength) {
        bytes = new Uint8Array(bin.buffer, bin.byteOffset + byteOffset, byteLength);
      }
    } else if (image.uri !== undefined) {
      const response = await fetch(new URL(image.uri, modelUrl));
      if (response.ok) {
        bytes = new Uint8Array(await response.arrayBuffer());
      }
    }
    if (bytes !== undefined) {
      result.push({ index, mimeType: image.mimeType, bytes });
    }
  }
  return result;
}

function createHDRDataTexture(image) {
  const data = new Uint16Array(image.data.buffer, image.data.byteOffset, image.data.length);
  const texture = new THREE.DataTexture(data, image.width, image.height, THREE.RGBAFormat, THREE.HalfFloatType);
  texture.colorSpace = THREE.LinearSRGBColorSpace;
  texture.minFilter = THREE.LinearFilter;
  texture.magFilter = THREE.LinearFilter;
  texture.generateMipmaps = true;
  texture.flipY = false;
  texture.needsUpdate = true;
  return texture;
}

function resolveImageIndex(gltf, map) {
  const association = gltf.parser.associations.get(map);
  const reference = Array.isArray(association) ? association[0] : association;
  const textureIndex = reference?.textures;
  if (typeof textureIndex !== "number") {
    return undefined;
  }
  const source = gltf.parser.json.textures?.[textureIndex]?.source;
  return typeof source === "number" ? source : undefined;
}

async function applyUltraHDRTextures(gltf, modelUrl) {
  const response = await fetch(modelUrl);
  if (!response.ok) {
    return;
  }
  const images = await extractGlbImages(await response.arrayBuffer(), modelUrl);
  const byIndex = new Map(images.map((image) => [image.index, image]));
  const fallbackIndex = images.length === 1 ? images[0].index : undefined;
  const usages = [];
  const totalUsages = new Map();
  gltf.scene.traverse((object) => {
    if (!object.isMesh || object.material === undefined || object.material === null) {
      return;
    }
    const materials = Array.isArray(object.material) ? object.material : [object.material];
    for (const material of materials) {
      const map = material.map;
      if (map === undefined || map === null) {
        continue;
      }
      usages.push({ material, map, imageIndex: resolveImageIndex(gltf, map) ?? fallbackIndex });
      totalUsages.set(map, (totalUsages.get(map) ?? 0) + 1);
    }
  });

  const replaced = new Map();
  for (const { imageIndex } of usages) {
    if (imageIndex === undefined || replaced.has(imageIndex) || !byIndex.has(imageIndex)) {
      continue;
    }
    const image = byIndex.get(imageIndex);
    if (image.mimeType !== undefined && image.mimeType !== "image/jpeg") {
      continue;
    }
    const decoded = await loadUltraHDRImageFromBytes(image.bytes, { colorSpace: "linear-srgb" });
    if (decoded === undefined) {
      continue;
    }
    replaced.set(imageIndex, createHDRDataTexture(decoded));
  }

  const replacedMaps = new Map();
  for (const { material, map, imageIndex } of usages) {
    const texture = imageIndex !== undefined ? replaced.get(imageIndex) : undefined;
    if (texture === undefined) {
      continue;
    }
    material.map = texture;
    material.needsUpdate = true;
    replacedMaps.set(map, (replacedMaps.get(map) ?? 0) + 1);
  }
  for (const [map, count] of totalUsages) {
    if (replacedMaps.get(map) === count) {
      map.dispose();
    }
  }
}

export function initModel(canvas, modelUrl) {
  if (canvas === null) {
    console.debug("Model canvas is null!");
    return;
  }

  // True HDR requires the WebGPU canvas to actually accept rgba16float with
  // extended tone mapping (Safari ignores the format, WebKit bug 333331) on an
  // HDR-capable display/canvas. Without it the HDR texture would render
  // clipped through an SDR output, so the original SDR texture is kept.
  const hdrCapablePromise = (async () => (await checkWebGPUHDRCanvas()) && (checkHDRCanvas() || checkDynamicRangeHigh()))();

  const loader = new GLTFLoader();
  scene = new THREE.Scene();
  canvas.scene = scene;

  loader.load(
    modelUrl,
    function (gltf) {
      model = gltf.scene;
      model.traverse((element) => {
        if (element?.material?.type != undefined) {
          let targetMaterial = new THREE.MeshBasicMaterial();
          THREE.MeshBasicMaterial.prototype.copy.call(targetMaterial, element.material);
          element.material = targetMaterial;
        }
      });
      model.position.y = -1.0;
      scene.add(model);

      void (async () => {
        if (!(await hdrCapablePromise)) {
          return;
        }
        await applyUltraHDRTextures(gltf, new URL(modelUrl, window.location.href));
      })().catch((error) => console.error("Failed to apply UltraHDR textures", error));
    },
    function () {
      //console.debug( ( xhr.loaded / xhr.total * 100 ) + '% loaded' );
    },
    function (error) {
      console.debug("An error happened", error);
    }
  );

  void (async () => {
    const hdrCapable = await hdrCapablePromise;
    if (hdrCapable) {
      // Stock three delivers an HDR canvas (float16 + extended tone mapping) via `outputType`.
      renderer = new WebGPURenderer({ canvas: canvas, antialias: true, outputType: THREE.HalfFloatType });
      renderer.toneMapping = THREE.NoToneMapping;
    } else {
      renderer = new THREE.WebGLRenderer({ canvas: canvas, antialias: true });
    }
    const parentWidth = renderer.domElement.parentNode.clientWidth;
    const parentHeight = renderer.domElement.parentNode.clientHeight;

    camera = new THREE.PerspectiveCamera(40, parentWidth / parentHeight, 0.25, 20);

    camera.position.set(0, 6, 10);
    camera.lookAt(0, 0, 0);

    const ratio = window.devicePixelRatio || 1;
    renderer.setPixelRatio(ratio);

    renderer.setSize(parentWidth, parentHeight);
    renderer.setAnimationLoop(animate);
    renderer.setClearColor(0x000000, 0);
    controls = new OrbitControls(camera, renderer.domElement);
    controls.autoRotate = true;
    controls.autoRotateSpeed = 0.05;
    controls.minPolarAngle = 0;
    controls.maxPolarAngle = Math.PI * 0.5;
    controls.maxDistance = 18;
    controls.minDistance = 4;

    window.addEventListener("resize", () => {
      camera.aspect = canvas.parentNode.clientWidth / canvas.parentNode.clientHeight;
      camera.updateProjectionMatrix();
      renderer.setSize(canvas.parentNode.clientWidth, canvas.parentNode.clientHeight);
    });

    canvas.renderer = renderer;
  })().catch((error) => console.error("Failed to initialize renderer", error));
}

function animate() {
  setTimeout(function () {
    requestAnimationFrame(animate);
  }, 1000 / 30);
  //requestAnimationFrame(animate);

  // required if controls.enableDamping or controls.autoRotate are set to true
  controls.update();
  renderer.render(scene, camera);
}

window.initModel = initModel;
