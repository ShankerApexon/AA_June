const archiver = require('archiver');

async function zipAndSendFolder(res, folderPath, zipFileName) {
  const archive = archiver('zip', {
    zlib: { level: 9 },
  });

  // Set response headers
  res.setHeader('Content-Type', 'application/zip');
  res.setHeader('Content-Disposition', `attachment; filename=${zipFileName}`);

  // Event to handle errors during archiving
  archive.on('error', (err) => {
    console.error('Error during archive:', err);
    res.status(500).send('Error during archive');
  });

  // Event to send the response after the archive is finalized
  archive.on('end', () => {
    console.log('Archive has been finalized');
    // Finalize the response only if it hasn't been sent already
    if (!res.headersSent) {
      res.status(200).send({  
      });
    }
  });

  // Pipe the archive to the response
  archive.pipe(res);

  // Add the directory to the archive
  archive.directory(folderPath, false);

  // Finalize the archive
  archive.finalize();
}

module.exports = {
  zipAndSendFolder
  }
