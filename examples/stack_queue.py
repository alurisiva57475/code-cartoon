from collections import deque

stack = []
queue = deque()

for item in ["a", "b", "c"]:
    stack.append(item)
    queue.append(item)

print("stack pops:", stack.pop(), stack.pop())
print("queue pops:", queue.popleft(), queue.popleft())
