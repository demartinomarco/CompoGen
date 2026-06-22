import type { DatasetItem } from "../types";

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
    group: "Lissa",
    specification:
      "Generate a class diagram for a library management system with books, users, loans, reservations, and penalties.",
    referenceDiagram:
      "Reference relations: Users borrow books through loans; reservations target books; overdue loans create penalties.",
  },
  {
    value: "drone",
    label: "drone",
    group: "Lissa",
    specification:
      "Create a sequence diagram for a drone inspection task. The operator starts the mission, the drone captures images, and the backend analyzes defects.",
    referenceDiagram:
      "Reference sequence: Operator → Mission planner → Drone → Image service → Analysis backend → Report generator.",
  },
  {
    value: "idk",
    label: "idk",
    group: "Lissa",
    specification:
      "Draft a component architecture for a generic IoT monitoring platform with devices, gateways, storage, alerts, and a web dashboard.",
    referenceDiagram:
      "Reference architecture: Devices send data to gateways; gateways publish events; backend stores data and triggers alerts.",
  },
] satisfies DatasetItem[];

export const datasetGroups = ["Polimi", "Lissa"] as const;
