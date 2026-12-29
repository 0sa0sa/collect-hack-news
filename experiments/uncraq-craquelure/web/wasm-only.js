// Our wrapper around the page's unchanged inference.js: hide WebGPU (the sandbox has no GPU) so ONNX Runtime
// Web goes straight to its WebAssembly path, as the page itself falls back to without a GPU.
Object.defineProperty(WorkerNavigator.prototype, 'gpu', {get: () => undefined, configurable: true});
await import('./inference.js');
postMessage({ready: true});
