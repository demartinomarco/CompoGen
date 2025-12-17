from typing import List

import torch
import torch.nn as nn
import torch.optim as optim
from torch import Tensor

from uml_generator.evalutation.plantuml_parser import Graph


def sinkhorn(P: Tensor, iters=20) -> Tensor:
    for _ in range(iters):
        P = P / (P.sum(dim=1, keepdim=True) + 1e-8)
        P = P / (P.sum(dim=0, keepdim=True) + 1e-8)
    return P


class GraphSimilarity:
    def __init__(self, first_graph: Graph, second_graph: Graph):
        self.first_graph = first_graph
        self.second_graph = second_graph
        self.n = None
        self.pad_graphs_to_same_size()

    def compute_similarity(self) -> float:
        A_Y = torch.tensor(
            self.first_graph.adjacency_matrix, dtype=torch.float32
        )
        A_X = torch.tensor(
            self.second_graph.adjacency_matrix, dtype=torch.float32
        )

        P = nn.Parameter(torch.rand(self.n, self.n))
        optimizer = optim.Adam([P], lr=0.01)

        for step in range(2000):
            optimizer.zero_grad()
            P_soft = sinkhorn(torch.softmax(P, dim=1))
            A_perm = P_soft @ A_Y @ P_soft.t()
            loss = torch.nn.functional.mse_loss(A_perm, A_X)
            loss.backward()
            optimizer.step()

            if step % 200 == 0:
                print(f"Step {step}, Loss = {loss.item():.4f}")

        return loss.item()

    def pad_graphs_to_same_size(self):
        """
        Pads two graphs so that their adjacency matrices have the same dimensions.
        Padding is added at the end. Component names are not modified.
        """

        size1 = len(self.first_graph.adjacency_matrix)
        size2 = len(self.second_graph.adjacency_matrix)

        target_size = max(size1, size2)
        self.n = target_size

        def pad_matrix(matrix: List[List[int]], current_size: int) -> List[List[int]]:
            # Deep copy to avoid mutating input
            padded = [row[:] + [0] * (target_size - current_size) for row in matrix]

            # Add new zero rows if needed
            for _ in range(target_size - current_size):
                padded.append([0] * target_size)

            return padded

        self.first_graph = Graph(
            adjacency_matrix=pad_matrix(self.first_graph.adjacency_matrix, size1),
            component_names=self.first_graph.component_names,
        )

        self.second_graph = Graph(
            adjacency_matrix=pad_matrix(self.second_graph.adjacency_matrix, size2),
            component_names=self.second_graph.component_names,
        )