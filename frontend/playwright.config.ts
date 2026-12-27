import {defineConfig} from "@playwright/test"

export default defineConfig({
  testDir: "./e2e", workers: 1, retries: 0, timeout: 60_000, expect:{timeout:15_000},
  reporter: [["list"],["html",{open:"never"}]],
  use:{
    baseURL: process.env.GEOMIND_URL||"http://127.0.0.1:8317",
    channel: process.env.GEOMIND_BROWSER||undefined,
    launchOptions: {args:["--enable-unsafe-swiftshader"]},
    screenshot:"only-on-failure",trace:"retain-on-failure",
    viewport:{width:1366,height:880}
  }
})
