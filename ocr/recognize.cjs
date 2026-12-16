'use strict';
const { createRequire } = require('node:module');
const { dirname, join, resolve } = require('node:path');

async function recognize(files) {
  const packageDir = process.env.STUDIO_OCR_PACKAGES || __dirname;
  const load = createRequire(join(resolve(packageDir), 'package.json'));
  const { createWorker } = load('tesseract.js');
  const dataDir = dirname(load.resolve('@tesseract.js-data/eng/package.json'));
  const worker = await createWorker('eng', 1, {
    langPath: join(dataDir, '4.0.0_best_int'),
    cacheMethod: 'none',
  });
  try {
    const pages = [];
    for (const filename of files) {
      const result = await worker.recognize(filename);
      pages.push(result.data.text);
    }
    process.stdout.write(JSON.stringify(pages));
  } finally {
    await worker.terminate();
  }
}
recognize(process.argv.slice(2)).catch(error => {
  process.stderr.write(error.message + '\n');
  process.exitCode = 1;
});
