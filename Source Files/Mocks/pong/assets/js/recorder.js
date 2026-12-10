let video, recordButton, playButton, downloadButton;
let stream, mediaRecorder, recordedBlobs, sourceBuffer, mediaSource;
let frameRate;

function handleSourceOpen() {
  console.debug("MediaSource opened");
  sourceBuffer = mediaSource.addSourceBuffer('video/webm; codecs="vp8"');
  console.debug("Source buffer: ", sourceBuffer);
}

function handleDataAvailable(event) {
  if (event.data && event.data.size > 0) {
    recordedBlobs.push(event.data);
  }
}

function handleStop(event) {
  console.debug("Recorder stopped: ", event);
  const superBuffer = new Blob(recordedBlobs, { type: "video/webm" });
  video.src = window.URL.createObjectURL(superBuffer);
}

function stopRecording() {
  mediaRecorder.stop();
  //console.debug("Recorded Blobs: ", recordedBlobs);
  video.controls = true;
}

function play() {
  video.play();
}

function toggleRecording() {
  if (recordButton.textContent === "Start Recording") {
    startRecording();
  } else {
    stopRecording();
    recordButton.textContent = "Start Recording";
    playButton.disabled = false;
    downloadButton.disabled = false;
  }
}

function download() {
  const blob = new Blob(recordedBlobs, { type: "video/webm" });
  const url = window.URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.style.display = "none";
  a.href = url;
  a.download = "video.webm";
  document.body.appendChild(a);
  a.click();
  setTimeout(() => {
    document.body.removeChild(a);
    window.URL.revokeObjectURL(url);
  }, 100);
}

function startRecording() {
  let options = { mimeType: "video/webm" };
  recordedBlobs = [];
  try {
    mediaRecorder = new MediaRecorder(stream, options);
  } catch (e0) {
    console.debug("Unable to create MediaRecorder with options Object: ", e0);
    try {
      options = { mimeType: "video/webm,codecs=vp9" };
      mediaRecorder = new MediaRecorder(stream, options);
    } catch (e1) {
      console.debug("Unable to create MediaRecorder with options Object: ", e1);
      try {
        options = "video/vp8"; // Chrome 47
        mediaRecorder = new MediaRecorder(stream, options);
      } catch (e2) {
        alert(
          "MediaRecorder is not supported by this browser.\n\n" +
            "Try Firefox 29 or later, or Chrome 47 or later, " +
            "with Enable experimental Web Platform features enabled from chrome://flags."
        );
        console.error("Exception while creating MediaRecorder:", e2);
        return;
      }
    }
  }
  console.debug("Created MediaRecorder", mediaRecorder, "with options", options);
  recordButton.textContent = "Stop Recording";
  playButton.disabled = true;
  downloadButton.disabled = true;
  mediaRecorder.onstop = handleStop;
  mediaRecorder.ondataavailable = handleDataAvailable;
  mediaRecorder.start(100); // collect 100ms of data
  console.debug("MediaRecorder started", mediaRecorder);
}

export function setupRecorder(fps) {
  frameRate = fps;
  const canvas = document.getElementById("game");

  /* Module scope: handleSourceOpen (fired on 'sourceopen') references
     mediaSource, a function-local const here was out of its reach. */
  mediaSource = new MediaSource();
  mediaSource.addEventListener("sourceopen", handleSourceOpen, false);

  video = document.querySelector("video");
  recordButton = document.querySelector("button#record");
  playButton = document.querySelector("button#play");
  downloadButton = document.querySelector("button#download");

  recordButton.onclick = toggleRecording;
  playButton.onclick = play;
  downloadButton.onclick = download;

  if (fps === undefined) {
    stream = canvas.captureStream();
    fps = "unlimited";
  } else {
    stream = canvas.captureStream(fps);
  }
  stream = canvas.captureStream(frameRate); // frames per second
  console.debug(`Started stream capture from canvas element at ${fps}: `, stream);
}

/*
document.addEventListener("DOMContentLoaded", function () {
  setupRecorder();
});
*/
