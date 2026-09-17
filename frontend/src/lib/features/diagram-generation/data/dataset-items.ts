import type { DatasetItem } from "../types";

/**
 * A collection of dataset items used for diagram generation testing and benchmarking.
 * Each item contains a specification (problem description) and a reference diagram.
 */
export const datasetItems = [
  {
    value: "20200105",
    label: "Polimi 20200105",
    group: "Polimi",
    specification:
      "Consider the following problem: in several courses, students are looking for other peers to create study groups or project development teams. Students have specific characteristics (e.g., the study course they are taking, the classes they are attending, a set of time slots they can dedicate to collaborate with others as part of a study group/project) and issue requests concerning study groups or projects related to specific courses or topics (e.g., a student may want to collaborate with others to take the Software Engineering II research project on quantum computing). We aim to develop a software system that supports students in defining their profile and in formulating their requests. The system then performs a matching between issued requests and sends to all interested users those requests that constitute a best match.",
    referenceDiagram: `@startuml
[Web Client] --( Registration_I
[Web Client] --( Login_I
[Web Client] --( Profile_Handling_I
[Web Client] --( Request_Handling_I
[Web Client] --( Matching_Handling_I
[Authenticator Manager] -- Registration_I
[Authenticator Manager] -- Login_I
[Authenticator Manager] --( Getter_Setter_I
[Profile Manager] -- Profile_Handling_I
[Profile Manager] --( Getter_Setter_I
[Request Manager] --( Getter_Setter_I
[Request Manager] -- Request_Handling_I
[Request Manager] -- Matching_Handling_I
[Request Manager] --( Message_Handling_I
[Request Manager] --( Matching_I
[SMTP Server] -- Message_Handling_I
[Matcher] -- Matching_I
[Matcher] --( Getter_Setter_I
[Data Handler] -- Getter_Setter_I
[Data Handler] --( Data_Handling_I
[User Profile] -- Data_Handling_I
[Request] -- Data_Handling_I
@endum`,
  },
  {
    value: "20240312",
    label: "20240312",
    group: "Polimi",
    specification:
      "Create a state machine for an autonomous delivery robot. Include idle, loading, navigating, avoiding obstacles, delivering, and returning states.",
    referenceDiagram:
      "Reference flow: Idle → Loading → Navigating → Delivering → Returning. Obstacle detection can temporarily interrupt navigation.",
  },
  {
    value: "20230111",
    label: "20230111",
    group: "Polimi",
    specification:
      "Model a smart parking system where drivers reserve slots, sensors detect occupancy, and the backend updates availability in real time.",
    referenceDiagram:
      "Reference entities: Driver app, reservation service, parking sensors, payment service, and availability dashboard.",
  },
  {
    value: "bbb",
    label: "bbb",
    group: "LiSSA",
    specification: `The application is a web-based real-time collaboration platform designed to support virtual meetings, online teaching, and remote teamwork by enabling users to communicate and interact within structured meeting sessions. The system allows authorized users to create, start, and manage meetings while maintaining the full state of each session, including participants, shared content, and communication history. Multiple meetings can run concurrently, and users are notified about relevant
lifecycle events such as meeting start and termination. Access to meetings is controlled through authentication mechanisms typically delegated to external systems, with users joining through a web client using secure tokens and permissions defined by integrated platforms.
Within a meeting, the application provides real-time communication capabilities, including audio conferencing, video streaming, and screen sharing. Users can join audio sessions either with a microphone, in listen-only mode, or through optional phone-based access, while the system ensures low latency and acceptable quality of service. Video communication allows multiple participants to share their webcams simultaneously, and screen sharing enables presenters to broadcast their workspace to others. In addition to audiovisual communication, the system supports interactive features such as public and private chat, ensuring that messages are scoped to the relevant meeting context and visible only to intended recipients.
The platform enables users to upload presentation files, including office documents and PDFs, which are automatically converted into formats suitable for browser-based rendering. During this process, users receive feedback on the conversion status, and once available, the content can be shared and navigated collaboratively. Participants can annotate presentations through a shared whiteboard, with all changes synchronized in real time across connected clients. The system guarantees consistency of the meeting state by propagating updates such as chat messages, annotations, and user actions to all participants, while ensuring that each client is only aware of the data relevant to its own meeting.
The application also supports recording functionality by capturing events and media generated during a meeting. After the meeting ends, these recordings are processed and made available for later playback, enabling asynchronous access to session content. Integration with external systems is a key aspect of the platform, as it exposes APIs that allow third-party applications, such as learning management systems, to create and manage meetings, generate access links, and embed the collaboration experience within their own environments.
From a non-functional perspective, the system is expected to scale to support a large number of concurrent users and sessions by distributing workload across multiple processing units and avoiding single points of bottleneck. It must deliver low-latency performance for real-time interactions and maintain reliability throughout the duration of meetings, ensuring that failures in individual components do not compromise the overall service. Security requirements include the use of encrypted communication channels and strict enforcement of access control policies. The user interface is delivered as a responsive web application that operates on modern browsers and adapts to different device types without requiring the installation of native software.
The system manages various types of data, including meeting metadata, user session information, and communication logs, as well as event streams used for recording and post-processing. It is designed to be deployed on server environments accessible via standard web protocols and supports configuration and operational management by administrators without requiring changes to the application code. The overall solution assumes that users have access to compatible browsers and stable network connectivity, and that identity management and authentication are handled by external systems integrated with the platform.`,
    referenceDiagram: `@startuml
[BBB Web] -- BBB_Web_I
[BBB Web] --( Redis_PubSub_I
[Apps] -- Apps_I
[Apps] --( Redis_DB_I
[Apps] --( Redis_PubSub_I
[WebRTC SFU] -- WebRTC_SFU_I
[WebRTC SFU] --( Redis_PubSub_I
[Redis PubSub] -- Redis_PubSub_I
[HTML5 Server] -- HTML5_Server_I
[HTML5 Server] --( Redis_PubSub_I
[Redis DB] -- Redis_DB_I
[FreeSWITCH] -- FreeSWITCH_I
[Presentation Conversion] -- Presentation_Conversion_I
[Presentation Conversion] --( BBB_Web_I
[Presentation Conversion] --( Redis_PubSub_I
[FSESL] -- FSESL_I
[FSESL] --( FreeSWITCH_I
[FSESL] --( Redis_PubSub_I
[HTML5 Client] -- HTML5_Client_I
[HTML5 Client] --( HTML5_Server_I
[Kurento] -- Kurento_I
[Kurento] --( WebRTC_SFU_I
[Recording Service] -- Recording_Service_I
[Recording Service] --( Redis_DB_I
@enduml`,
  },
  {
    value: "drone",
    label: "drone",
    group: "LiSSA",
    specification:
      "Create a sequence diagram for a drone inspection task. The operator starts the mission, the drone captures images, and the backend analyzes defects.",
    referenceDiagram:
      "Reference sequence: Operator → Mission planner → Drone → Image service → Analysis backend → Report generator.",
  },
  {
    value: "idk",
    label: "idk",
    group: "LiSSA",
    specification:
      "Draft a component architecture for a generic IoT monitoring platform with devices, gateways, storage, alerts, and a web dashboard.",
    referenceDiagram:
      "Reference architecture: Devices send data to gateways; gateways publish events; backend stores data and triggers alerts.",
  },
] satisfies DatasetItem[];

/**
 * The set of valid dataset groups available for filtering and organization.
 */
export const datasetGroups = ["Polimi", "LiSSA"] as const;
