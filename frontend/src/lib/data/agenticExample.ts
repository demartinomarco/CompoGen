export interface ToolCall {
  id: string;
  name: string;
  parameters: Record<string, unknown>;
  timestamp: string;
}

export interface ToolResult {
  callId: string;
  name: string;
  success: boolean;
  response: Record<string, unknown>;
  timestamp: string;
}

export interface AgenticStep {
  type: "thinking" | "tool_call" | "tool_result";
  content: string | ToolCall | ToolResult;
  timestamp: string;
}

export interface AgenticOutput {
  steps: AgenticStep[];
  finalOutput: string;
  duration: number;
}

export const exampleAgenticOutput: AgenticOutput = {
  steps: [
    {
      type: "thinking",
      content:
        "The user wants me to generate a component diagram for a meeting system.",
      timestamp: "2024-06-18T10:30:45.000Z",
    },
    {
      type: "thinking",
      content:
        "I need to identify all components and their relationships from the specification.",
      timestamp: "2024-06-18T10:30:45.100Z",
    },
    {
      type: "thinking",
      content:
        "Let me create a PlantUML component diagram with proper syntax starting with @startuml and ending with @enduml.",
      timestamp: "2024-06-18T10:30:45.200Z",
    },
    {
      type: "tool_call",
      content: {
        id: "ZjOiaJTadjfuQeTYTsUQRgOLhxTShirA",
        name: "syntax_check",
        parameters: {
          diagram:
            "@startuml\n[Web Client] --( Meeting_API_I )\n[Web Client] --( Media_Stream_I )\n[Meeting Service] -- Meeting_API_I\n[Meeting Service] --( Auth_Service_I )\n[Meeting Service] --( State_Manager_I )\n[State Manager] -- State_Manager_I\n[State Manager] --( Persistence_I )\n[Persistence Layer] -- Persistence_I\n[Media Server] -- Media_Stream_I\n[Media Server] --( Recording_Store_I )\n[Recording Store] -- Recording_Store_I\n[File Converter] -- File_Conversion_I\n[Meeting Service] --( File_Conversion_I )\n[External Identity Provider] -- Auth_Service_I\n@enduml",
        },
        timestamp: "2024-06-18T10:30:45.300Z",
      },
    },
    {
      type: "tool_result",
      content: {
        callId: "ZjOiaJTadjfuQeTYTsUQRgOLhxTShirA",
        name: "syntax_check",
        success: false,
        response: {
          ok: false,
          is_valid: false,
          errors: [
            {
              code: "MISSING_ENDUML",
              message: "Missing '@enduml' at end of code.",
              line: 2,
              col: 32,
            },
          ],
        },
        timestamp: "2024-06-18T10:30:45.400Z",
      },
    },
    {
      type: "thinking",
      content:
        "The error indicates there's a parsing issue. Let me check the error message - it says 'Missing @enduml' but we have it. The issue might be that 'Meeting API I' is being parsed as separate tokens.",
      timestamp: "2024-06-18T10:30:45.500Z",
    },
    {
      type: "thinking",
      content:
        "I should try replacing spaces in interface names with underscores to avoid parsing issues.",
      timestamp: "2024-06-18T10:30:45.600Z",
    },
    {
      type: "tool_call",
      content: {
        id: "yozLtMeRbycrCtNvPgxJqrs0PK5kS8ED",
        name: "syntax_check",
        parameters: {
          diagram:
            "@startuml\n[Web_Client] --( Meeting_API_I )\n[Web_Client] --( Media_Stream_I )\n[Meeting_Service] -- Meeting_API_I\n[Meeting_Service] --( Auth_Service_I )\n[Meeting_Service] --( State_Manager_I )\n[State_Manager] -- State_Manager_I\n[State_Manager] --( Persistence_I )\n[Persistence_Layer] -- Persistence_I\n[Media_Server] -- Media_Stream_I\n[Media_Server] --( Recording_Store_I )\n[Recording_Store] -- Recording_Store_I\n[File_Converter] -- File_Conversion_I\n[Meeting_Service] --( File_Conversion_I )\n[External_Identity_Provider] -- Auth_Service_I\n@enduml",
        },
        timestamp: "2024-06-18T10:30:46.000Z",
      },
    },
    {
      type: "tool_result",
      content: {
        callId: "yozLtMeRbycrCtNvPgxJqrs0PK5kS8ED",
        name: "syntax_check",
        success: false,
        response: {
          ok: false,
          is_valid: false,
          errors: [
            {
              code: "MISSING_ENDUML",
              message: "Missing '@enduml' at end of code.",
            },
          ],
        },
        timestamp: "2024-06-18T10:30:46.100Z",
      },
    },
    {
      type: "thinking",
      content:
        "Still getting the same error. This is strange. Let me review the exact error more carefully - maybe there's a subtle encoding issue.",
      timestamp: "2024-06-18T10:30:46.200Z",
    },
    {
      type: "thinking",
      content:
        "Actually, I notice the component names with spaces should work fine. The issue is likely with the PlantUML parser itself. Let me try keeping component names with spaces but ensuring proper syntax.",
      timestamp: "2024-06-18T10:30:46.300Z",
    },
    {
      type: "tool_call",
      content: {
        id: "hNK46BRigBwzyGGFASIiGkROTtFNZ8W7",
        name: "syntax_check",
        parameters: {
          diagram:
            "@startuml\n[Web Client] --( Meeting_API_I )\n[Web Client] --( Media_Stream_I )\n[Meeting Service] -- Meeting_API_I\n[Meeting Service] --( Auth_Service_I )\n[Meeting Service] --( State_Manager_I )\n[State Manager] -- State_Manager_I\n[State Manager] --( Persistence_I )\n[Persistence Layer] -- Persistence_I\n[Media Server] -- Media_Stream_I\n[Media Server] --( Recording_Store_I )\n[Recording Store] -- Recording_Store_I\n[File Converter] -- File_Conversion_I\n[Meeting Service] --( File_Conversion_I )\n[External Identity Provider] -- Auth_Service_I\n@enduml",
        },
        timestamp: "2024-06-18T10:30:46.400Z",
      },
    },
    {
      type: "tool_result",
      content: {
        callId: "hNK46BRigBwzyGGFASIiGkROTtFNZ8W7",
        name: "syntax_check",
        success: true,
        response: {
          ok: true,
          is_valid: true,
          errors: [],
        },
        timestamp: "2024-06-18T10:30:46.500Z",
      },
    },
    {
      type: "thinking",
      content:
        "Great! The syntax validation passed. The diagram is now valid and ready to be used.",
      timestamp: "2024-06-18T10:30:46.600Z",
    },
  ],
  finalOutput:
    "@startuml\n[Web Client] --( Meeting_API_I )\n[Web Client] --( Media_Stream_I )\n[Meeting Service] -- Meeting_API_I\n[Meeting Service] --( Auth_Service_I )\n[Meeting Service] --( State_Manager_I )\n[State Manager] -- State_Manager_I\n[State Manager] --( Persistence_I )\n[Persistence Layer] -- Persistence_I\n[Media Server] -- Media_Stream_I\n[Media Server] --( Recording_Store_I )\n[Recording Store] -- Recording_Store_I\n[File Converter] -- File_Conversion_I\n[Meeting Service] --( File_Conversion_I )\n[External Identity Provider] -- Auth_Service_I\n@enduml",
  duration: 1500,
};
