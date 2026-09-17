import { spawn } from "child_process";
import path from "path";
import fs from "fs"; // Added to verify the file path explicitly
import type { RequestHandler } from "./$types";

/**
 * API Endpoint to render PlantUML diagrams into SVG format.
 * 
 * This handler receives a PlantUML source string via a POST request,
 * invokes the local PlantUML Java engine via a pipe, and returns
 * the resulting SVG image.
 *
 * @param {RequestHandler} event - SvelteKit request handler event.
 * @returns {Promise<Response>} The rendered SVG image or an error response.
 */
export const POST: RequestHandler = async ({ request }) => {
  const { source } = await request.json();

  if (typeof source !== "string" || source.trim().length === 0) {
    return new Response("Missing PlantUML source.", {
      status: 400,
      headers: {
        "Content-Type": "text/plain; charset=utf-8",
      },
    });
  }

  // 1. Resolve and verify the exact path where Node is looking for the jar
  const jarPath = path.resolve(process.cwd(), "bin/plantuml-1.2026.6.jar");

  if (!fs.existsSync(jarPath)) {
    return new Response(
      `PlantUML engine missing. Node is looking at: ${jarPath}\n` +
        `Please ensure plantuml.jar is placed accurately in that exact directory.`,
      {
        status: 500,
        headers: {
          "Content-Type": "text/plain; charset=utf-8",
        },
      },
    );
  }

  try {
    const svg = await new Promise<string>((resolve, reject) => {
      const child = spawn("java", ["-jar", jarPath, "-tsvg", "-pipe"], {
        env: {
          ...process.env,
          PLANTUML_LIMIT_SIZE: "16384",
        },
      });

      let stdoutData = "";
      let stderrData = "";

      // 2. CRITICAL: Catch errors on the stdin pipe itself.
      // This absorbs the EPIPE break and prevents the Node process from crashing.
      child.stdin.on("error", (err) => {
        // We don't reject here; let the child process 'close' event handle the cleanup
        console.error("Spawning stream pipe warning:", err.message);
      });

      child.stdout.on("data", (data) => {
        stdoutData += data.toString();
      });

      child.stderr.on("data", (data) => {
        stderrData += data.toString();
      });

      child.on("error", (err) => {
        reject(new Error(`Failed to initialize Java engine: ${err.message}`));
      });

      child.on("close", (code) => {
        if (code !== 0) {
          reject(
            new Error(
              `PlantUML execution failed (Code ${code}): ${stderrData}`,
            ),
          );
        } else {
          resolve(stdoutData);
        }
      });

      // Stream the code to Java
      child.stdin.write(source);
      child.stdin.end();
    });

    return new Response(svg, {
      status: 200,
      headers: {
        "Content-Type": "image/svg+xml; charset=utf-8",
        "Cache-Control": "no-store",
      },
    });
  } catch (err) {
    console.error(err);

    return new Response(
      err instanceof Error ? err.message : "Failed to render PlantUML diagram.",
      {
        status: 500,
        headers: {
          "Content-Type": "text/plain; charset=utf-8",
        },
      },
    );
  }
};
