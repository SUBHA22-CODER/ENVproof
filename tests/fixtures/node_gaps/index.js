const debug = require("debug");
const ms = require("ms");
const slugify = require("slugify");

const key = process.env.API_KEY;

module.exports = { key, log: debug("app"), wait: ms("1s"), slug: (text) => slugify(text, { lower: true }) };
