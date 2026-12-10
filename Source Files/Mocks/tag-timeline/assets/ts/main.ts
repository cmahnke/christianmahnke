import { TimelineVisualizer } from "./tag-timeline.js";

const url = "/meta/posts/index.json";
const tagsUrl = "/meta/tags/index.json";

document.addEventListener("DOMContentLoaded", () => {
  /* The instance wires itself to the container; no reference is kept. */
void new TimelineVisualizer("timeline-container", url, tagsUrl);
});