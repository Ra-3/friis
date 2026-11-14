import { useEffect, useState } from "react";

import { type Api, ApiProblem } from "../api/client";
import type { ReadinessStatus, VersionInfo } from "../api/types";

/** Whether the service this page talks to is up, and which one it is. */
export function StatusView({ api, apiUrl }: { api: Api; apiUrl: string }) {
  const [readiness, setReadiness] = useState<ReadinessStatus | null>(null);
  const [version, setVersion] = useState<VersionInfo | null>(null);
  const [problem, setProblem] = useState<ApiProblem | null>(null);

  useEffect(() => {
    Promise.all([api.readiness(), api.version()]).then(
      ([ready, info]) => {
        setReadiness(ready);
        setVersion(info);
      },
      (caught: unknown) =>
        setProblem(caught instanceof ApiProblem ? caught : new ApiProblem("The status did not load", null)),
    );
  }, [api]);

  return (
    <div className="view">
      <h1>Service status</h1>
      <p className="lede">
        This page talks to the FRIIS API at <span className="address">{apiUrl}</span>.
      </p>
      {problem && (
        <div className="problem" role="alert">
          <strong>{problem.title}.</strong> {problem.detail}
        </div>
      )}
      {readiness && (
        <>
          <p className={`status status--${readiness.status}`}>
            {readiness.status === "ready" ? "Ready to answer questions." : "Not ready: a check below failed."}
          </p>
          <table className="checks">
            <thead>
              <tr>
                <th scope="col">Check</th>
                <th scope="col">Result</th>
              </tr>
            </thead>
            <tbody>
              {Object.entries(readiness.checks).map(([name, result]) => (
                <tr key={name}>
                  <th scope="row">{name.replaceAll("_", " ")}</th>
                  <td>{result}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </>
      )}
      {version && (
        <p className="quiet">
          {version.name} {version.version}, {version.environment} environment
        </p>
      )}
    </div>
  );
}
