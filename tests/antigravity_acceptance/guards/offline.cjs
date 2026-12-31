// Browser reviewer fixtures run entirely in memory. Block outbound Node sockets.
const net = require('node:net');
const dgram = require('node:dgram');
function offline() {
  throw new Error('Network disabled for reviewer tests');
}
net.Socket.prototype.connect = offline;
dgram.Socket.prototype.connect = offline;
dgram.Socket.prototype.send = offline;
