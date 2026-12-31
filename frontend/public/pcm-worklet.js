class SyntraPcmProcessor extends AudioWorkletProcessor {
  constructor(options) {
    super();
    const opts = (options && options.processorOptions) || {};
    this._targetSamples = opts.targetSamples || 16000;
    this._buffer = new Float32Array(this._targetSamples);
    this._offset = 0;
  }

  process(inputs) {
    const input = inputs && inputs[0];
    if (!input || input.length === 0) return true;
    const channel = input[0];
    if (!channel || channel.length === 0) return true;

    let i = 0;
    while (i < channel.length) {
      const remaining = this._targetSamples - this._offset;
      const toCopy = Math.min(remaining, channel.length - i);
      this._buffer.set(channel.subarray(i, i + toCopy), this._offset);
      this._offset += toCopy;
      i += toCopy;

      if (this._offset >= this._targetSamples) {
        const out = this._buffer;
        this.port.postMessage(out.buffer, [out.buffer]);
        this._buffer = new Float32Array(this._targetSamples);
        this._offset = 0;
      }
    }
    return true;
  }
}

registerProcessor("syntra-pcm-processor", SyntraPcmProcessor);
