// Monaco is bundled locally so no code or captured data is fetched from a CDN.
import Editor, { loader } from "@monaco-editor/react";
import * as monaco from "monaco-editor";
import EditorWorker from "monaco-editor/editor/editor.worker?worker";
import JsonWorker from "monaco-editor/language/json/json.worker?worker";
import { useApp } from "@/stores/app";

self.MonacoEnvironment = {
  getWorker: (_id: string, label: string) => (label === "json" ? new JsonWorker() : new EditorWorker()),
};
loader.config({ monaco });

export default function CodeEditor({ value, language, onChange, height = 360 }: {
  value: string; language: string; onChange?: (value: string) => void; height?: number | string;
}) {
  const { theme } = useApp();
  return (
    <div className="overflow-hidden rounded-md border">
      <Editor
        height={height}
        value={value}
        language={language}
        theme={theme === "dark" ? "vs-dark" : "light"}
        onChange={(next) => onChange?.(next ?? "")}
        options={{ readOnly: !onChange, minimap: { enabled: false }, fontSize: 12.5, scrollBeyondLastLine: false, automaticLayout: true, wordWrap: "on" }}
      />
    </div>
  );
}
